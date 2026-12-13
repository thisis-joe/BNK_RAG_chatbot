"""Index disclosure table rows. Offsets always refer to the original DB string."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re

import pandas as pd


SOURCE = "BNK 예적금 공시 PDF"
HEADINGS = {
    "가입대상": ("가입대상", "가입자격"),
    "가입금액": ("가입금액", "가입(월불입)금액", "저축한도", "납입금액"),
    "가입기간": ("가입기간", "계약기간"),
    "기본금리": ("기본이율", "기본금리"),
    "우대금리": ("우대이율", "우대금리"),
    "이자지급": ("이자지급시기", "이자지급방법", "이자지급방식"),
    "만기후이율": ("만기후이율", "만기후금리"),
    "중도해지": ("중도해지이율", "중도해지금리", "중도해지"),
    "일부 인출": ("분할인출", "분할해지", "일부인출", "일부해지"),
    "재예치": ("재예치", "자동재예치"),
    "휴일 만기": (),
    "예금자보호": ("예금자보호여부", "예금자보호"),
    "상품특징": ("상품특징",),
    "가입방법": ("가입채널", "가입방법", "거래방법", "신규가입방법"),
    "수수료": ("수수료", "수수료우대"),
    "서류": ("필요서류", "제출서류", "구비서류", "가입시필요서류"),
}
TOPIC = {heading: topic for topic, headings in HEADINGS.items() for heading in headings}
# Stop at the next table row, never in the middle of a proviso or a repeated rate header.
BOUNDARIES = set("""
대상예금 가입좌수 상품유형 판매기간 판매한도 적립방법 적립방식 회전기간 만기이자 이자계산방법
원금및이자 원금또는 지급제한 최고이율 최고금리 연계·제휴 연계·제휴서비스내용 만기앞당김 만기앞당김해지 자동만기해지 무통장거래
세제혜택 자동이체 양도 질권설정 계약의해지 계약해지방법 휴면예금및 만기후 처리방법
위법계약해지권 위법계약 자료열람요구권 자료열람 유의사항 특별중도해지 부가서비스 기타사항
""".split())
TABLES = {"만기후이율", "기본금리", "우대금리", "중도해지"}


def key(s):
    return "".join(s.split())


@dataclass(frozen=True)
class Span:
    row: object
    start: int
    end: int

    @property
    def text(self):
        return self.row.content[self.start:self.end]

    def citation(self):
        row = self.row

        def optional(name):
            value = getattr(row, name, None)
            return None if pd.isna(value) else value

        return dict(documentId=int(row.id), title=row.title, category=row.category,
                    productName=row.product_name, institution=row.institution, source=row.source,
                    sourceUrl=optional("source_url"), productType=optional("product_type"),
                    score=1.0, snippet=self.text)


@dataclass(frozen=True)
class Clause:
    topic: str
    label: str
    value: str
    spans: tuple[Span, ...]

    @property
    def product(self):
        return self.spans[0].row.product_name

    def search_text(self):
        return f"{self.product} {self.topic} {self.label} {self.value}"


def _join_chunks(rows):
    # sync_deposits strips whitespace around 1400-character chunks with 180 overlap.
    text, positions = "", []
    for number, row in sorted(rows, key=lambda item: item[0]):
        if number != len(positions) + 1:
            return "", []
        body = row.content.split("\n\n", 1)[-1] if row.content.startswith("[출처파일]") else row.content
        overlap = 0
        if text:
            overlap = next((i for i in range(180, 150, -1) if text.endswith(body[:i]) and len(body) >= i), 0)
            if not overlap:
                return "", []
        start = len(text) - overlap
        text += body[overlap:]
        positions.append((start, len(text), row, len(row.content) - len(body)))
    return text, positions


def _spans(positions, start, end):
    for left, right, row, offset in positions:
        if left <= start < end <= right:
            yield Span(row, offset + start - left, offset + end - left)
            return
    for left, right, row, offset in positions:
        if left <= start < right:
            stop = min(right, end)
            yield Span(row, offset + start - left, offset + stop - left)
            start = stop


def _heading(line):
    label = key(line)
    if "▣" in label and not label.startswith("▣"):
        label = label.split("▣", 1)[0]
    if label in TOPIC:
        return label, TOPIC[label]
    if label in BOUNDARIES or label.startswith("☞") and "고객의이해" in label:
        return label, ""
    stripped = label.lstrip("▶▣■")
    if stripped.startswith(("계좌의만기가휴일", "만기가휴일", "만기일이휴일")):
        return "", "휴일 만기"
    if stripped.startswith(("상품특징:", "상품특징：")):
        return "상품특징", "상품특징"
    if label.startswith(("▣해지:", "▣해지：")):
        return label, ""
    return None


def _page(text, positions):
    lines = list(re.finditer(r"(?m)^[^\S\n]*\S[^\n]*", text))
    cuts = []
    for line in lines:
        heading = _heading(line[0])
        if heading is None:
            continue
        label, topic = heading
        previous = cuts[-1][2] if cuts else ""
        if previous in TABLES and topic in {previous, "가입기간"}:
            continue
        cuts.append((line.start(), label, topic))
    for i, (start, label, topic) in enumerate(cuts):
        if not topic:
            continue
        end = cuts[i + 1][0] if i + 1 < len(cuts) else len(text)
        block = text[start:end].rstrip()
        if topic in {"상품특징", "예금자보호", "기본금리"}:
            block = re.split(r"\n\s*[23]\s*\n\s*(?:거래\s*조건|유의\s*사항)", block)[0].rstrip()
        block = re.sub(r"\n\s*구\s*분\s*\n\s*내\s*용$", "", block).rstrip()
        if topic == "예금자보호":
            block = re.sub(r"\n\s*3$", "", block).rstrip()
        if not label:
            value = block.lstrip(" ▶▣")
        elif topic == "상품특징" and re.match(r"^\s*[▶▣■]", block):
            value = re.split("[:：]", block, maxsplit=1)[-1]
        elif "▣" in block.splitlines()[0]:
            value = block.partition("▣")[2]
        else:
            value = block.partition("\n")[2]
        yield Clause(topic, label, value.strip(), tuple(_spans(positions, start, start + len(block))))


def _pdf(pages):
    # An explicit continuation at the top of the next page belongs to the last
    # row only within this version and only if page numbers are consecutive.
    pending = None
    last = None
    for number, rows in sorted(pages.items()):
        text, positions = _join_chunks(rows)
        if pending:
            if number == last + 1:
                start = end = None
                for line in re.finditer(r"(?m)^[^\S\n]*\S[^\n]*", text):
                    if _heading(line[0]):
                        break
                    if start is None:
                        if re.fullmatch(r"(?:페이지)?\d+(?:[-/]\d+)?", key(line[0])):
                            continue
                        note = line[0].strip().startswith(("※", "단,", "(단", "다만", "주1)", "(주1)"))
                        cell = re.match(r"(?:\d+(?:개월|년|[.]|[)])|[①-⑳(]|연\d|구분)", key(line[0]))
                        if not note and not (pending.topic in TABLES and cell):
                            break
                        start = line.start()
                    end = line.end()
                if start is not None:
                    pending = Clause(pending.topic, pending.label, pending.value + "\n" + text[start:end],
                                     pending.spans + tuple(_spans(positions, start, end)))
            yield pending
            pending = None
        for clause in _page(text, positions):
            if pending:
                yield pending
            pending = clause
        if pending and not text.rstrip().endswith(pending.spans[-1].text):
            yield pending
            pending = None
        last = number
    if pending:
        yield pending


def index(bank: str, docs: pd.DataFrame, products=()):
    """Return one unambiguous active disclosure per product, grouped by topic."""
    if docs.empty or bank not in {"BNK부산은행", "BNK경남은행"}:
        return {}
    selected = docs[(docs.institution == bank) & (docs.source == SOURCE)]
    if products:
        selected = selected[selected.product_name.isin(products)]
    files = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in selected.itertuples(index=False):
        if not row.product_name or not isinstance(row.content, str):
            continue
        if "약관" in row.title or "특약" in row.title:
            continue
        digest = re.search(r"(?m)^\[SHA256\] ([0-9a-f]{64})$", row.content)
        if row.content.startswith("[출처파일]"):
            if not digest or f"[상품명] {row.product_name}\n" not in row.content:
                continue
        version = digest[1] if digest else getattr(row, "source_url", None)
        page = re.search(r" p(\d+)-(\d+)$", row.title)
        number, part = (int(page[1]), int(page[2])) if page else (int(row.id), 1)
        files[row.product_name][version][number].append((part, row))
    result = {}
    for name, versions in files.items():
        if len(versions) != 1:
            continue
        by_topic = defaultdict(list)
        for clause in _pdf(next(iter(versions.values()))):
            by_topic[clause.topic].append(clause)
        result[name] = {topic: rows[0] for topic, rows in by_topic.items()
                        if len({key(row.value) for row in rows}) == 1 and rows[0].value}
    return result


def rank(catalog, names, topics):
    """Search across the bank. Interleave requested topics across named products."""
    order = dict.fromkeys(topics)
    if "기본금리" in order or "상품특징" in order:
        order.setdefault("가입기간")
    if "가입기간" in order or "가입금액" in order:
        order.setdefault("상품특징")
    preferred = dict.fromkeys(n for n in names if n in catalog)
    for products in (preferred, sorted(catalog.keys() - preferred.keys())):
        for topic in order:
            for name in products:
                if row := catalog[name].get(topic):
                    yield row

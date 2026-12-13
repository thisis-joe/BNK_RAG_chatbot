"""Extract short, self-contained passages for one already resolved disclosure."""
from __future__ import annotations

from collections import defaultdict
import re

from clause_index import BOUNDARIES, SOURCE, TOPIC, Clause, _join_chunks, _spans, key


def _pages(bank, docs, product):
    """Require one version and the same page/part convention as clause_index."""
    if not product or docs.empty or bank not in {"BNK부산은행", "BNK경남은행"}:
        return
    selected = docs[(docs.institution == bank) & (docs.source == SOURCE) & (docs.product_name == product)]
    pages, versions = defaultdict(list), set()
    for row in selected.itertuples(index=False):
        if "약관" in row.title or "특약" in row.title:
            continue
        if not isinstance(row.content, str):
            return
        page = re.search(r" p(\d+)-(\d+)$", row.title)
        number, part = (int(page[1]), int(page[2])) if page else (int(row.id), 1)
        if row.content.startswith("[출처파일]"):
            meta, sep, _ = row.content.partition("\n\n")
            digest = re.search(r"(?m)^\[SHA256\] ([0-9a-f]{64})$", meta)
            if (not sep or not digest or not page or f"[상품명] {product}" not in meta.splitlines()
                    or f"[페이지] {number}" not in meta.splitlines()):
                return
            versions.add(digest[1])
        else:
            versions.add(getattr(row, "source_url", None))
        pages[number].append((part, row))
    if len(versions) != 1:
        return
    previous = None
    result = []
    for number, rows in sorted(pages.items()):
        body, positions = _join_chunks(rows)
        if not body or (previous is not None and number != previous + 1):
            return
        # A page number is layout, never part of a continuation or its citation.
        prefix = re.match(r"\s*(?:페이지\s*)?\d+(?:\s*[-/]\s*\d+)?[ \t]*\n", body)
        result.append((body, positions, prefix.end() if prefix else 0))
        previous = number
    return result


# Section names, including rows that only delimit the preceding answer.
_HEADINGS = set(TOPIC) | BOUNDARIES | set("""
가입제한 가입금액및가입기간 예금과목 월불입액 입금한도 입금제한 목표금액 판매좌수 모집기간
가입통화 거래중지 거래제한 기타제한사항 전환가입 예금담보대출 이자결산일 원금및이자지급제한
최종이율 적용이율 이벤트우대이율 거래실적우대이율 특별해지 이벤트 위치인증 수수료면제
납입기간 지급대상 지급금액 상품개요및특징 거래조건
""".split())
_TOGETHER = ({"판매기간", "판매한도", "판매좌수"}, {"가입대상", "가입제한", "가입좌수"})
_RATES = {"우대이율", "우대금리", "기본금리", "기본이율", "가입기간", "계약기간"}


def _sections(text):
    lines = list(re.finditer(r"(?m)^[ \t]*(\S[^\n]*)", text))
    start, label, skip = 0, "", 0
    for i, line in enumerate(lines):
        if i < skip:
            continue
        # The first column may wrap over several lines, or share a line with ▣.
        name, skip = "", i + 1
        for j in range(i, min(i + 3, len(lines))):
            column, bullet, _ = lines[j][1].partition("▣")
            if not column:
                break
            name += key(column)
            if name in _HEADINGS:
                skip = j + 1
            if bullet or len(name) > 14:
                break
        name = "".join(key(m[1].partition("▣")[0]) for m in lines[i:skip])
        if name not in _HEADINGS:
            bullet_row = "▣" in line[1] or i + 1 < len(lines) and lines[i + 1][1].startswith("▣")
            if not (bullet_row and re.fullmatch("[가-힣]{2,12}", name)):
                continue
        if name in _RATES and label.endswith(("이율", "금리")) and (
                name in ("가입기간", "계약기간") or name == label or
                name.startswith("우대") and label in ("이벤트우대이율", "거래실적우대이율", "적용이율")):
            continue
        if name != label and any({name, label} <= group for group in _TOGETHER):
            continue
        if line.start(1) > start:
            yield label, start, line.start(1)
        label, start = name, line.start(1)
    yield label, start, len(text)


def _clean(s):
    return " ".join(s.split())


def _parts(label, block):
    """Keep a whole row when possible. Split long lists only at peer boundaries."""
    if len(_clean(block)) <= 330:
        yield 0, len(block)
        return
    if not any(term in label for term in ("우대", "이벤트", "서비스", "수수료", "적용이율")):
        return
    # A separate note above the rate table may describe a procedure in full.
    # Retain any following provisos. Stop only at a new named field or table.
    intro = re.split(r"(?m)^[ \t]*(?:구\s*분|[①-⑳■]|\(\d+\))", block, 1)[0]
    note = re.search(r"(?m)^[ \t]*※", intro)
    if note:
        field = re.search(r"(?m)^[ \t]*※\s*[^:：\n]{2,12}[:：]", intro[note.end():])
        stop = note.end() + field.start() if field else len(intro)
        yield note.start(), stop
    for marker in (r"▣|■", r"\(\d+\)", r"[①-⑳]"):
        cuts = [m.start() for m in re.finditer(rf"(?m)^[ \t]*(?:{marker})", block)]
        if len(cuts) < 2:
            continue
        for start, end in zip(cuts, cuts[1:] + [len(block)]):
            item = block[start:end]
            if len(_clean(item)) <= 330:
                yield start, end
                continue
            # An overlong scale may still have a complete set of explanatory
            # notes. Never cut a note to fit or detach a "단, ..." exception.
            note = re.search(r"(?m)^[ \t]*※", item)
            if note and not key(item[note.end():]).startswith(("단,", "다만")):
                yield start + note.start(), end
        return


def _complete(label, value):
    flat = key(value)
    body = flat.removeprefix(label).strip("▣▶■※☞")
    if len(value) > 330 or not body or flat.endswith(("단,", "다만", "※", "~", "및", "또는", ":", ",", "경우에는")):
        return False
    if any(flat.count(a) > flat.count(b) for a, b in ("()", "[]", "「」", "“”")):
        return False
    if body.startswith(("단,", "다만", "예시", "아래", "위의", "상기")) and label not in flat:
        return False
    return len(body) >= 4 or body in {"불가", "가능", "없음"}


def _passages(pages):
    # Maintain a page-local map to the original DB offsets, even for a note
    # continuing across a page break or the overlap between two DB chunks.
    chunks, offsets, cursor = [], [], 0
    for body, positions, prefix in pages:
        chunks.append(body[prefix:])
        end = cursor + len(body) - prefix
        offsets.append((cursor, end, prefix, positions))
        cursor = end + 1
    text = "\n".join(chunks)
    for label, left, right in _sections(text):
        block = text[left:right].rstrip()
        if label in {"상품개요및특징", "거래조건"} or not label and "상품설명서" in block:
            continue
        for begin, stop in _parts(label, block):
            start = left + begin
            end = start + len(block[begin:stop].rstrip())
            value = _clean(text[start:end])
            if not _complete(label, value):
                continue
            spans = tuple(span for lo, hi, prefix, positions in offsets if lo < end and start < hi
                          for span in _spans(positions, prefix + max(start - lo, 0), prefix + min(end, hi) - lo))
            yield Clause(TOPIC.get(label, label) or "세부조건", label, value, spans)

"""Index disclosure table rows. Offsets always refer to the original DB string."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from dataclasses import dataclass, replace
import re

import pandas as pd


SOURCE = "BNK 예적금 공시 PDF"
HEADINGS = {
    "가입대상": ("가입대상", "가입자격", "가입대상및제출서류"),
    "가입금액": ("가입금액", "가입(월불입)금액", "저축한도", "납입금액", "저축금액", "월불입액",
             "저축방법", "가입금액및적립한도", "가입금액및가입기간", "납입한도"),
    "가입기간": ("가입기간", "계약기간", "가입(계약)기간", "납입기간", "의무가입기간"),
    "기본금리": ("기본이율", "기본금리"),
    "우대금리": ("우대이율", "우대금리", "이벤트이율"),
    "이자지급": ("이자지급", "이자지급시기", "이자지급방법", "이자지급방식", "이자산출근거및이자지급방법",
             "이자산출근거및이자지급시기", "결산", "이자지급시기및계산방법"),
    "만기후이율": ("만기후이율", "만기후금리"),
    "중도해지": ("중도해지이율", "중도해지금리", "중도해지"),
    "일부 인출": ("분할인출", "분할해지", "일부인출", "일부해지"),
    "재예치": ("재예치", "자동재예치"),
    "휴일 만기": (),
    "가입제한": ("가입제한", "가입좌수"),
    "비대면거래제한": ("비대면개설및해지제한", "비대면거래제한"),
    "적립방법": ("적립방법", "적립방식"),
    "자동이체": ("자동이체",),
    "입금한도": ("입금한도",),
    "신규초입금": ("신규초입금",),
    "입금제한": ("입금제한", "입금가능자금", "입금가능자금및거래제한", "입·출금및제한사항"),
    "목표금액": ("목표금액",),
    "일시납": ("일시납허용",),
    "판매한도": ("판매한도", "모집한도", "판매좌수"),
    "판매기간": ("판매기간", "모집기간"),
    "특별중도해지": ("특별중도해지",),
    "해지방법": ("계약의해지", "계약해지방법", "해지방법"),
    "자동만기해지": ("자동만기해지",),
    "만기앞당김": ("만기앞당김", "만기앞당김해지", "만기앞당김지급"),
    "부분인출": ("부분인출",),
    "납부유예": ("납부유예",),
    "가입통화": ("가입통화", "거래가능통화"),
    "회전기간": ("회전기간",),
    "세제혜택": ("세제혜택",),
    "적용이율": ("적용이율",),
    "지원금": ("지원금", "매칭지원금"),
    "특판": ("특판이벤트",),
    "전환가입": ("전환가입", "상품전환"),
    "전환신규": ("전환신규",),
    "연계가입": ("연계가입",),
    "예금과목": ("예금과목",),
    "상품유형": ("상품유형",),
    "거래방식": ("거래방식",),
    "발행형식": ("발행형식",),
    "이자계산": ("이자계산방법", "이자계산방식", "이자산출근거"),
    "적용세율": ("적용세율", "세율의적용"),
    "무통장거래": ("무통장거래",),
    "거래중지계좌": ("거래중지", "거래중지계좌", "거래중지계좌편입및해제"),
    "지급제한": ("원금및이자지급제한", "원금또는이자지급제한"),
    "예금담보대출": ("예금담보대출",),
    "한도대출모계좌": ("한도대출모계좌",),
    "양도": ("양도", "양도양수", "양도,질권설정", "양도및담보제공", "양도및질권설정"),
    "교부대상권종": ("교부대상권종",),
    "교부가능량": ("교부가능량",),
    "착오송금반환": ("착오송금반환",),
    "자격상실": ("자격상실",),
    "발전기금": ("발전기금출연",),
    "잔액증명서": ("잔액증명서",),
    "위험등급": ("판매사부여위험등급",),
    "원금비보장": ("원금비보장",),
    "특별수수료우대": ("특별수수료우대서비스",),
    "거래제한": ("거래제한사항", "거래제한", "제한사항", "거래제한및상품특성"),
    "기타제한사항": ("기타제한사항",),
    "가입가능시간": ("가입가능시간",),
    "거래방법": (),
    "예금자보호": ("예금자보호여부", "예금자보호"),
    "상품특징": ("상품특징",),
    "가입방법": ("가입채널", "가입방법", "거래방법", "신규가입방법", "계약의신규", "가입가능채널"),
    "수수료": ("수수료", "수수료우대", "수수료면제", "수수료혜택", "수수료우대서비스"),
    "서류": ("필요서류", "제출서류", "구비서류", "가입시필요서류", "가입시제출서류", "징구서류"),
}
TOPIC = {heading: topic for topic, headings in HEADINGS.items() for heading in headings}
# A deposit can also be the subject of a rate exception. Keep the amount
# searchable without making every mention an amount request in followup.
TOPIC["개설보증금"] = "개설보증금"
# Stop at the next table row, never in the middle of a proviso or a repeated rate header.
BOUNDARIES = set("""
대상예금 만기이자
원금및이자 원금또는 지급제한 최고이율 최고금리 최종이율
연계·제휴 연계·제휴서비스내용 질권설정 휴면예금및 휴면예금및출연 만기후 처리방법
위법계약해지권 위법계약 자료열람요구권 자료열람 유의사항 부가서비스 기타사항 담보제공
계좌분할 우대서비스 기타서비스 해외송금항목및한도 소득공제 비과세
계좌부활 청년우대형주택청약종합저축전환 세금우대관련
수수료및보수 해지시불이익 투자위험등급의미
가입기간ㆍ이율 가입기간및고시이자율 계약기간중중도해지수수료 만기일 예금만기 이자소득
월납입한도변경 가능기간 상품개요및특징 신청및가입 지원금적립
최저가입금액 최고가입금액 기본이자율 이자율 자동저축 신용정보원정보교환
기준지수 만기지수 만기지급일 모집기간중중도해지금리 원금및 모집기간이자
지급방법 예금해지 만기해지 참고사항 정부기여금 1%이자지원금 신규
적용이자율 금융소비자보호법 편입상품
""".split())
TABLES = {"만기후이율", "기본금리", "우대금리", "중도해지", "적용이율"}
LABELS = BOUNDARIES | TOPIC.keys()
PREFIXES = {label[:i] for label in LABELS for i in range(1, len(label))}
LINES = re.compile(r"(?m)^[^\S\n]*\S[^\n]*")
PAGE_NUMBER = re.compile(r"(?:페이지)?\d+(?:[-/]\d+)?")
MARK = re.compile("[▣▪•]")
INLINE = re.compile(r"\s*([•▪▣■□▶\uf071\uf09f]?)\s*([가-힣() \t]{2,26})[:：]\s*(?=\S)")
PAYMENT = re.compile(r"\s*이자\s*지급\s*(방법|시기|방식)\s+(?=만기|예금별|월이자)")
NEGATIVE = re.compile(r"\s*[•▪▣■□\uf071\uf09f]\s*(중도\s*해지|만기\s*후\s*이율)\s+(?=불가|없음)")
AVAILABILITY = re.compile(r"\s*(예금\s*담보\s*대출|한도\s*대출\s*모계좌|무통장\s*거래)\s+"
                          r"(?=[OX]?\s*(?:가\s*능|불\s*가))")
CHANNEL = re.compile(r"\s*가입\s*가능\s*채널\s+(?=\S)")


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
    for i, (left, right, row, offset) in enumerate(positions):
        if left <= start < right:
            stop = min(right, end)
            if stop < end and i + 1 < len(positions):
                # Move the seam inside the overlap to a line boundary. Do
                # not duplicate the shared text or cut through a numbered item.
                shared = max(start, positions[i+1][0])
                overlap = row.content[offset + shared - left:offset + stop - left]
                marker = re.search(r"\n(?=[ \t]*(?:[①-⑳]|\d+[.)]|※|\(?주\d*\)))", overlap)
                split = marker.start() if marker else overlap.rfind("\n")
                if split >= 0 and shared + split > start:
                    stop = shared + split + 1
            yield Span(row, offset + start - left, offset + stop - left)
            start = stop


@dataclass(frozen=True)
class _Cut:
    start: int
    value_start: int
    label: str
    topic: str


def _cuts(text, previous=""):
    """Read only whole labels. Keep the offsets even when a label spans lines."""
    lines = list(LINES.finditer(text))
    labels = [key(line[0]) for line in lines]
    skip = -1
    nested = False
    for i, line in enumerate(lines):
        if i <= skip:
            continue
        raw = labels[i]
        label = MARK.split(raw, 1)[0]
        end = i
        best = (label, i)
        while label in PREFIXES and end + 1 < len(lines) and not MARK.search(labels[end]):
            end += 1
            part = MARK.split(labels[end], 1)[0]
            if not part:
                break
            label += part
            if label in LABELS:
                best = label, end
        label, end = best
        start = line.start()
        value = lines[end].end()
        if match := MARK.search(lines[end][0]):
            value = lines[end].start() + match.start()
        topic = TOPIC.get(label, "")
        plain = raw.lstrip("▶▣■▪")
        before = labels[i-1] if i else ""
        after = labels[end+1] if end + 1 < len(lines) else ""
        inline = INLINE.match(line[0])
        if (inline and (key(inline[2]) in TOPIC or key(inline[2]) == "편입상품")
                and (previous not in TABLES or inline[1] in {"\uf071", "\uf09f"})
                and (TOPIC.get(key(inline[2])) != previous or previous in {
                    "가입대상", "가입금액", "가입기간", "일부 인출", "재예치"})):
            label = key(inline[2])
            topic, value = TOPIC.get(label, ""), start + inline.end()
        elif channel := CHANNEL.match(line[0]):
            label, topic, value = "가입가능채널", "가입방법", start + channel.end()
        elif cell := AVAILABILITY.match(line[0]):
            label = topic = key(cell[1])
            value = start + cell.end()
        elif payment := PAYMENT.match(line[0]):
            label = "이자지급" + payment[1]
            topic, value = "이자지급", start + payment.end()
        elif negative := NEGATIVE.match(line[0]):
            label = key(negative[1])
            topic, value = TOPIC[label], start + negative.end()
        elif raw.startswith("●이계약은예금자보호법"):
            label = topic = "예금자보호"
            value = start + line[0].index("●") + 1
        elif plain.startswith(("계좌의만기가휴일", "만기가휴일", "만기일이휴일")) and previous not in {"재예치", "자동만기해지"}:
            label, topic, value = "", "휴일 만기", start
        elif plain in {"상품특징", "특별수수료우대서비스"} or raw == "\uf071상품특징":
            label = raw.lstrip("▶■\uf071")
            topic = TOPIC[label]
        elif (raw.startswith(("본상품설명서는", "<이자계산예시", "<계산예시"))
              or previous in {"양도", "잔액증명서", "전환가입"} and raw.startswith(("▶", "\uf071"))
              and not raw[1:].startswith(("단,", "다만", "예외", "※"))):
            label, topic = raw, ""
        elif plain.startswith(("상품특징:", "상품특징：")):
            label = topic = "상품특징"
            value = start + re.search("[:：]", line[0]).end()
        elif raw.startswith("계약의해지") and re.match(r"계약의\s*해지\s+\S", line[0].strip()):
            label, topic = "계약의해지", "해지방법"
            value = start + re.match(r"\s*계약의\s*해지\s+", line[0]).end()
        elif (plain in {"유의사항", "[유의사항]"} or raw.startswith(("준법감시인", "☞금리등아래", "☞이율등아래",
              "<부록>", "※예금상품설명을위한관련용어", "▶예금자에게발생", "▶만기전해지", "▶동상품은특판",
              "3.은행이용자가유의", "만기전해지", "■「주택공급", "■기타유의사항", "●따라서,"))
              or re.match(r"\d+\.(?:위법계약|자료열람|거래제한에관한|계약해지에관한|거래조건$)", raw)
              or raw.endswith("부가서비스)") or plain == "거래조건" or raw.lstrip("\uf071").startswith("중도해지수수료:")):
            label = raw
            if raw.endswith("부가서비스)") and before.startswith("("):
                # Include the wrapped service title in the boundary.
                j = i - 1
                while j and i-j < 3 and re.fullmatch(r"(?:\d+주|[가-힣]{2,6})", labels[j-1]):
                    j -= 1
                start = lines[j].start()
        elif raw == "이벤트" and after == "우대이율" and i+2 < len(lines) and "특판" in labels[i+2]:
            label, topic = "이벤트우대이율", "특판"
        elif label == "적립방법" and "장려금" in before:
            topic = ""
        elif label == "가입금액" and after.startswith("(자동이체금액)"):
            topic = ""
        elif label not in LABELS:
            continue
        # Special-offer and optional service tables repeat the product headings.
        # Keep their conditions together, never substitute them for ordinary terms.
        if previous == "일시납" and label in {"가입금액", "가능기간"}:
            continue
        if label == "가입기간" and after and labels[end+2:end+3] == ["이자소득"]:
            continue
        if topic == "특판" or raw.endswith("부가서비스)"):
            nested = True
        elif nested and (topic in {"가입기간", "가입금액", "가입방법", "가입대상", "기본금리",
                                   "우대금리", "적용이율"} or label == "상품유형" or
                         topic == "자동이체" and not after.startswith("▣")):
            continue
        else:
            nested = False
        # A repeated period/rate column is not a new contractual term.
        if topic == "가입기간" and after == "기본이율" and value == lines[end].end():
            continue
        if previous in TABLES:
            if topic in {"가입기간", "회전기간"} and value == lines[end].end() and not MARK.match(after):
                continue
            if topic == previous or label == "이자율":
                continue
            if previous == "기본금리" and topic == "우대금리" and before in HEADINGS["기본금리"]:
                continue
            if previous == "우대금리" and (before == "공과금" or topic == "기본금리" and
                                       (after.endswith("%") or after == "최고이벤트이율")):
                continue
            if previous == "우대금리" and before == "최고이벤트이율":
                continue
        if previous == "수수료" and label in {"수수료", "우대서비스", "수수료면제"}:
            continue
        if (previous == "수수료" and label == "전환가입" and "신규가입" in labels[max(0, i-4):i]
                and "면제기간" in labels[max(0, i-6):i]):
            continue  # parallel rows of the exemption period table
        if topic == "우대금리" and before in {"예ㆍ적금", "예·적금"}:
            start = lines[i-1].start()
        if (topic == "연계가입" and i-3 > skip and labels[i-2] == "→"
                and all(s.endswith(("계좌", "적금", "통장", "예금")) for s in (labels[i-3], before))):
            start = lines[i-3].start()
        if previous == "특별중도해지" and label == "적용이율":
            continue
        if previous in {"최고금리", "최고이율"} and topic in {"기본금리", "우대금리", "가입기간"} and (
                before in {"(연,세전)", "(연%,세전)", "가입기간", "기본이율", "우대이율"}):
            continue
        if topic and (before in {"담보내용", "월납입액"} or after.startswith(
                ("매칭지원금계산", "세전이자", "상속시", "기존주택청약"))):
            continue
        if label == "저축금액" and not re.search(r"\d|매월", after):
            continue
        skip = end
        previous = topic or label
        yield _Cut(start, value, label, topic)


def _continuation(row, prefix):
    """Only explicit notes, numbered lists and table cells cross page breaks."""
    for line in LINES.finditer(prefix):
        first = key(line[0])
        if PAGE_NUMBER.fullmatch(first):
            continue
        if first.startswith("※예금상품설명을위한관련용어"):
            break
        if first.startswith(("※", "단,", "(단", "다만", "주)", "☞단", "단서")) or re.match(r"\(?주\d+\)", first):
            return line.start()
        if row.topic in TABLES and re.match(r"(?:\d+(?:개월|년|[.]|[)])|[①-⑳(]|연\d|구분|☞중도해지|EX\)|[-→]|가입기간|계약기간|제공조건)", first):
            return line.start()
        if row.topic == "이자지급" and first == "산출근거":
            return line.start()
        if row.topic == "가입대상" and first.startswith("가.") and "다음" in row.value:
            return line.start()
        if row.topic == "예금자보호" and first.startswith("보호됩니다"):
            return line.start()
        if row.topic in {"수수료", "특별수수료우대"}:
            if first.startswith(("▣수수료", "①", "②", "□제공기간", "■제공기간", "□면제기간", "■면제기간")):
                return line.start()
            numbered = re.match(r"\((\d{1,2})\)", first)
            previous = re.findall(r"(?m)^\s*\((\d{1,2})\)", row.value)
            if numbered and previous and int(numbered[1]) == int(previous[-1]) + 1:
                return line.start()
        if (row.topic == "우대금리" and key(row.value).endswith("으") and first.startswith("면")
                and "%" in first and re.search(r"(?m)^\s*※.*우대", prefix)):
            return line.start()
        if row.topic == "전환신규" and "[예시]" in prefix:
            # A sentence can be split before a worked example. Require the
            # enumerated rule to resume in order before the next field.
            steps = "가나다라마바사아자차카타파하"
            prior = re.findall(rf"(?m)^\s*([{steps}])\.", row.value)
            if prior and prior[-1] != steps[-1]:
                following = steps[steps.index(prior[-1])+1]
                if re.search(rf"(?m)^\s*{following}\.\s*전환", prefix):
                    return line.start()
        if re.match(r"[가나다라마바사아자차카타파하]\.", first) and re.search(r"(?m)^\s*[가나다라마바사아자차카타파하]\.", row.value):
            return line.start()
        break
    return None


def _extend(row, text, positions, start, end):
    end = start + len(re.sub(r"\n\s*구\s*분\s*\n\s*내\s*용$", "", text[start:end]).rstrip())
    if end <= start:
        return row
    if row.topic == "예금자보호":
        end = start + len(re.sub(r"\n\s*3$", "", text[start:end]).rstrip())
    return Clause(row.topic, row.label, row.value + "\n" + text[start:end].strip(),
                  row.spans + tuple(_spans(positions, start, end)))


def _fee_follows(value, continuation):
    """Require a new table component, not just the same fee heading."""
    opening = key(value).lstrip("■□▪￭")
    following = key(continuation).lstrip("■□▪￭")
    if following.startswith("②"):
        return "①" in opening
    if following.startswith("▣수수료면제방법"):
        return "면제대상수수료" in opening and "수수료면제방법" not in opening
    if following.startswith("제공기간및제공중단"):
        return "제공조건" in opening and "제공기간및제공중단" not in opening
    if following.startswith(("수수료항목", "수수료우대서비스", "면제항목")):
        return (opening.startswith("제공조건") and "면제항목" not in opening
                and "면제횟수" not in opening and ("면제항목" in following or "면제횟수" in following))
    if following.startswith(("수수료면제기간", "제공기간", "면제기간")):
        return ("면제항목" in opening or "면제횟수" in opening) and "제공기간" not in opening
    return False


def _pdf(pages):
    pending = last = None
    summary = False
    for number, rows in sorted(pages.items()):
        text, positions = _join_chunks(rows)
        # Some PDFs prepend a short summary with different limits or omitted
        # provisos. Only parse the detailed disclosure, even on a shared page.
        for title in re.finditer(r"(?m)^[^\n]{1,80}상품\s*설명서[ \t]*$", text):
            if key(title[0]).endswith(("요약상품설명서", "핵심상품설명서")):
                summary = True
            elif summary:
                text = " " * title.end() + text[title.end():]
                summary = False
        if summary:
            continue
        text = re.sub(r"(?:\n\s*[123]\s*\n\s*(?:상품\s*개요\s*및\s*특징|유의\s*사항|거래\s*조건)\s*)+$", "", text)
        carry = pending and number == last + 1
        # A column header may be the very first line of a continued table.
        previous = ""
        if carry and pending.topic in TABLES and re.match(
                r"^(?:페이지)?(?:\d+(?:[-/]\d+)?)?(?:구분)?(?:(?:가입|계약)기간(?:이율|기본이율|적용[율률]|연이율)|"
                r"\(연%,세전\)|제공조건|[①-⑳])", key(text)):
            previous = pending.topic
        cuts = list(_cuts(text, previous))
        if pending:
            if carry:
                prefix = text[:cuts[0].start] if cuts else text
                start = _continuation(pending, prefix)
                if start is not None:
                    pending = _extend(pending, text, positions, start, len(prefix.rstrip()))
                    if not cuts:
                        last = number
                        continue
                # A repeated title can precede the remaining cells or caps.
                if (cuts and pending.topic in TABLES | {"수수료"} and cuts[0].topic == pending.topic
                        and (not prefix.strip() or start is not None or PAGE_NUMBER.fullmatch(key(prefix)))):
                    end = cuts[1].start if len(cuts) > 1 else len(text)
                    repeated = cuts[0]
                    continuation = text[repeated.value_start:end]
                    if pending.topic != "수수료" or _fee_follows(pending.value, continuation):
                        pending = _extend(pending, text, positions, repeated.start, len(text[:end].rstrip()))
                        cuts.pop(0)
                        if not cuts:
                            last = number
                            continue
            yield pending
            pending = None
        for i, cut in enumerate(cuts):
            if not cut.topic:
                continue
            final = i == len(cuts) - 1
            end = len(text) if final else cuts[i+1].start
            block = text[cut.start:end].rstrip()
            block = re.sub(r"\n\s*구\s*분\s*\n\s*내\s*용$", "", block).rstrip()
            if not final and cuts[i+1].label in {"거래조건", "유의사항", "상품개요및특징"}:
                block = re.sub(r"\n\s*[1-9]$", "", block).rstrip()
            if cut.topic == "예금자보호":
                block = re.sub(r"\n\s*3$", "", block).rstrip()
            end = cut.start + len(block)
            value = text[cut.value_start:end].strip()
            row = Clause(cut.topic, cut.label, value, tuple(_spans(positions, cut.start, end)))
            if final:
                pending = row
            else:
                yield row
        last = number
    if pending:
        yield pending


def _table_pair(first, second):
    """Only adjacent, complementary parts of one labelled table may combine."""
    if first.label != second.label:
        return False
    left, right = first.spans[-1], second.spans[0]
    if (left.row.id != right.row.id or left.end > right.start
            or key(left.row.content[left.end:right.start]) not in {"", "구분내용"}):
        return False
    if first.topic == "지원금":
        return (not first.value or first.value.startswith("※")) and key(second.value).startswith("이란?")
    return first.topic == "수수료" and _fee_follows(first.value, second.value)


def _combine(rows):
    """Merge complementary rows without resolving conflicting values by order."""
    first = rows[0]
    # Parallel cells with opposite answers need their column headers.
    if any(key(row.value) in {"가능불가", "불가가능"} for row in rows):
        return None
    if len({key(row.value) for row in rows}) == 1:
        return first if first.value else None
    if len(rows) > 1 and all(_table_pair(a, b) for a, b in zip(rows, rows[1:])):
        parts = [row for row in rows if row.value]
        value = "\n".join([parts[0].value, *(r.label + " " + r.value for r in parts[1:])])
        return replace(parts[0], value=value, spans=tuple(s for r in parts for s in r.spans))
    if len(rows) != 2:
        return None
    second = rows[1]
    pair = first.label, second.label
    if pair in {("가입금액", "저축한도"), ("가입통화", "거래가능통화"),
                ("해지방법", "계약의해지"), ("거래방법", "가입채널")}:
        value = first.value + "\n" + second.label + " " + second.value
    elif (first.topic in {"중도해지", "만기후이율"} and key(first.value) == "해당사항없음"
          and key(second.value).startswith(("불가", "없음"))):
        value = second.value
        first = replace(first, label=second.label)
    elif first.topic == "재예치" and key(first.value) == "O가능" and "신청고객에한하여" in key(second.value):
        value = second.value
    else:
        return None
    return replace(first, value=value, spans=first.spans + second.spans)


def _adjacent(rows):
    """Retain a common citation for physically adjacent, paired rows. The
    channel or amount to render still comes from its own cell only."""
    pairs = {("가입방법", "해지방법"), ("가입기간", "적립방법"),
             ("판매기간", "판매한도"), ("판매한도", "판매기간")}
    last = None
    for row in rows:
        if last and (last.topic, row.topic) in pairs:
            left, right = last.spans[-1], row.spans[0]
            if (left.row.id == right.row.id and left.end < right.start
                    and left.row.content[left.end:right.start].isspace()):
                common = last.spans[:-1] + (Span(left.row, left.start, right.end),) + row.spans[1:]
                last, row = replace(last, spans=common), replace(row, spans=common)
        if last:
            yield last
        last = row
    if last:
        yield last


def _topics(pages):
    grouped = defaultdict(list)
    for row in _adjacent(_pdf(pages)):
        grouped[row.topic].append(row)
        if row.label == "거래방법":
            grouped["거래방법"].append(replace(row, topic="거래방법"))
        if row.label == "가입금액및가입기간":
            grouped["가입기간"].append(replace(row, topic="가입기간"))
        if row.topic == "자동만기해지" and "휴일" in row.value:
            grouped["휴일 만기"].append(replace(row, topic="휴일 만기"))
        if row.topic == "예금과목" and "전환가입" in key(row.value):
            grouped["전환가입"].append(replace(row, topic="전환가입"))
    result = {topic: clause for topic, rows in grouped.items() if (clause := _combine(rows))}
    # Some disclosures put restrictions on deposits under transaction limits.
    limits = result.get("거래제한")
    if limits and "입금제한" not in grouped and re.search(
            r"입금제한|입금금액을제한|만입금가능", key(limits.value)):
        result["입금제한"] = replace(limits, topic="입금제한")
    return result


def index(bank: str, docs: pd.DataFrame, products=()):
    """Return one unambiguous active disclosure per product, grouped by topic."""
    if docs.empty or bank not in {"BNK부산은행", "BNK경남은행"}:
        return {}
    selected = docs[(docs.institution == bank) & (docs.source == SOURCE)]
    if products:
        selected = selected[selected.product_name.isin(products)]
    snapshot = _index(tuple(selected.columns), tuple(selected.itertuples(index=False)))
    return {name: dict(rows) for name, rows in snapshot.items()}


def _disclosure_version(row, page):
    """Check the import envelope before grouping pages by public product name."""
    meta, separator, _ = row.content.partition("\n\n")
    fields = meta.splitlines()
    if not separator or not page or len(fields) != 4:
        return None
    name = row.product_name
    titles = (name, name + " 상품설명서")
    digest = re.fullmatch(r"\[SHA256\] ([0-9a-f]{64})", fields[1])
    if (not digest or row.title[:page.start()] not in {f"{row.institution} {t}" for t in titles}
            or fields[0] not in {f"[출처파일] {t}.pdf" for t in titles}
            or fields[2:] != [f"[상품명] {name}", f"[페이지] {int(page[1])}"]):
        return None
    return digest[1]


def _terms_cover(pages):
    # Some imports have only a product name in both the PDF filename and DB
    # title. Check the cover, not references to the contract in the body.
    text, _ = _join_chunks(pages[min(pages)])
    for line in LINES.finditer(text):
        title = key(line[0])
        if PAGE_NUMBER.fullmatch(title) or title.startswith(("준법감시인", "유효기일")):
            continue
        return title.endswith(("특약", "약관"))
    return False


@lru_cache(maxsize=2)
def _index(columns, rows):
    # Cache public rows only. Schema, content and every source field take
    # part in equality, even when an import reuses IDs and page numbers.
    files = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in rows:
        if (not isinstance(row.product_name, str) or not row.product_name
                or not isinstance(row.title, str) or not isinstance(row.content, str)):
            continue
        if "약관" in row.title or "특약" in row.title:
            continue
        page = re.search(r" p(\d+)-(\d+)$", row.title)
        number, part = (int(page[1]), int(page[2])) if page else (int(row.id), 1)
        if row.content.startswith("[출처파일]"):
            version = _disclosure_version(row, page)
            if not version or not number or not part:
                continue
        else:
            version = getattr(row, "source_url", None)
        files[row.product_name][version][number].append((part, row))
    result = {}
    for name, versions in files.items():
        if len(versions) != 1:
            continue
        pages = next(iter(versions.values()))
        if not _terms_cover(pages):
            result[name] = _topics(pages)
    return result


RELATED = {
    "가입대상": ("가입제한", "비대면거래제한"),
    "가입제한": ("가입대상", "비대면거래제한"),
    "가입방법": ("가입가능시간", "비대면거래제한"),
    "가입금액": ("신규초입금", "입금한도", "입금제한", "적립방법", "목표금액", "자동이체"),
    "해지방법": ("거래방법", "비대면거래제한"),
    "일부 인출": ("부분인출",),
    "기본금리": ("적용이율", "특판"),
    "우대금리": ("거래방법",),
    "중도해지": ("특별중도해지",),
    "판매한도": ("판매기간",),
    "판매기간": ("판매한도",),
}


def rank(catalog, names, topics):
    """Search across the bank. Interleave requested topics across named products."""
    order = dict.fromkeys(topics)
    if "기본금리" in order or "상품특징" in order:
        order.setdefault("가입기간")
    if "가입기간" in order or "가입금액" in order:
        order.setdefault("상품특징")
    for topic in list(order):
        for related in RELATED.get(topic, ()):
            order.setdefault(related)
    preferred = dict.fromkeys(n for n in names if n in catalog)
    for products in (preferred, sorted(catalog.keys() - preferred.keys())):
        for topic in order:
            for name in products:
                if row := catalog[name].get(topic):
                    yield row

"""Extract short, self-contained passages for one already resolved disclosure."""
from __future__ import annotations

from collections import defaultdict
import re

from clause_index import BOUNDARIES, SOURCE, TOPIC, Clause, _join_chunks, _spans, key


def _pages(bank, docs, product, *, supplement=False):
    """Require one version and the same page/part convention as clause_index."""
    if not product or docs.empty or bank not in {"BNK부산은행", "BNK경남은행"}:
        return
    selected = docs[(docs.institution == bank) & (docs.source == SOURCE) & (docs.product_name == product)]
    return validated_pages(selected.itertuples(index=False), product, supplement)


def validated_pages(rows, product, supplement=False):
    pages, versions = defaultdict(list), set()
    for row in rows:
        if not isinstance(row.title, str):
            return
        if ("약관" in row.title or "특약" in row.title) != supplement:
            continue
        if supplement and not re.fullmatch(re.escape(f"{row.institution} {product}") + r" (?:특약|약관) p\d+-\d+", row.title):
            return
        if not isinstance(row.content, str):
            return
        page = re.search(r" p(\d+)-(\d+)$", row.title)
        number, part = (int(page[1]), int(page[2])) if page else (int(row.id), 1)
        if supplement:
            filename = row.title.removeprefix(row.institution + " ").rsplit(" p", 1)[0] + ".pdf"
            if row.content.partition("\n")[0] != f"[출처파일] {filename}":
                return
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
    if len(versions) != 1 or (supplement and min(pages) != 1):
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
특판기간 특판한도 최종이율 적용이율 이벤트이율 이벤트우대이율 거래실적우대이율 특별해지 이벤트 위치인증 수수료면제
납입기간 지급대상 지급금액 상품개요및특징 거래조건
""".split())
_TOGETHER = (
    {"판매기간", "판매한도", "판매좌수"},
    {"특판기간", "특판한도"},
    {"가입대상", "가입제한", "가입좌수"},
    {"가입금액", "계약기간", "가입기간"},
)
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
        # Some PDFs place both columns on one line without a bullet.
        first = line[1].split()[0].rstrip(":：")
        if name not in _HEADINGS and first in TOPIC and len(first) >= 4:
            name = first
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
        field = re.search(r"(?m)^[ \t]*※(?!\s*(?:단|다만|예외|제외|주의))[^:：\n]{2,12}[:：]",
                          intro[note.end():])
        stop = note.end() + field.start() if field else len(intro)
        yield note.start(), stop
    for marker in (r"▣|■", r"\(\d+\)", r"[①-⑳]"):
        peer = rf"(?m)^[ \t]*(?:{marker})(?!\s*(?:※|단,|다만|예외|제외|\(단))"
        cuts = [m.start() for m in re.finditer(peer, block)]
        if len(cuts) < 2:
            continue
        for start, end in zip(cuts, cuts[1:] + [len(block)]):
            item = block[start:end]
            if len(_clean(item)) <= 330:
                # Include leading restrictions when the first numbered entry
                # and its preamble fit in a single contiguous extract.
                if start == cuts[0] and "☞" in block[:start] and len(_clean(block[:end])) <= 330:
                    start = 0
                yield start, end
                continue
            # An overlong scale may still have a complete set of explanatory
            # notes. Never cut a note to fit or detach a "단, ..." exception.
            note = re.search(r"(?m)^[ \t]*※", item)
            if note and not key(item[note.end():]).startswith(("단,", "다만")):
                yield start + note.start(), end
        return


def _complete(label, value, limit=330):
    flat = key(value)
    body = flat.removeprefix(label).strip("▣▶■※☞")
    if not body or len(value) > limit or flat.endswith((
            "단,", "다만", "※", "~", "및", "또는", ":", ",", "경우에는", "구분내용", "구분주요내용",
            "다음과같은", "한하여", "하며", "주)", "다음과같습니다.", "대상은", "참조바랍니다.")):
        return False
    if any(flat.count(a) > flat.count(b) for a, b in ("()", "[]", "「」", "“”")):
        return False
    if body.startswith(("단,", "다만", "예시", "위의", "상기", "(단,")):
        return False
    if re.search(r"(?:단,|다만,?)[가-힣0-9]{0,3}$", flat):
        return False
    return len(body) >= 4 or body in {"불가", "가능", "없음"}


def _passages(pages, sections=_sections, *, limit=330):
    # Maintain a page-local map to the original DB offsets, even for a note
    # continuing across a page break or the overlap between two DB chunks.
    chunks, offsets, cursor = [], [], 0
    for body, positions, prefix in pages:
        chunks.append(body[prefix:])
        end = cursor + len(body) - prefix
        offsets.append((cursor, end, prefix, positions))
        cursor = end + 1
    text = "\n".join(chunks)
    for label, left, right in sections(text):
        block = text[left:right].rstrip()
        if sections is _sections and (label in {"상품개요및특징", "거래조건"} or not label and "상품설명서" in block):
            continue
        whole = len(_clean(block)) <= limit
        for begin, stop in ([(0, len(block))] if whole else _parts(label, block)):
            start = left + begin
            end = start + len(block[begin:stop].rstrip())
            value = _clean(text[start:end])
            if not _complete(label, value, limit):
                continue
            spans = tuple(span for lo, hi, prefix, positions in offsets if lo < end and start < hi
                          for span in _spans(positions, prefix + max(start - lo, 0), prefix + min(end, hi) - lo))
            yield Clause(TOPIC.get(label, label) or "세부조건", label, value, spans)


# Normalize vocabulary only for search. Values and citations always use the PDF.
_EQUIVALENTS = {
    "금리": "이율", "특별해지": "특별중도해지", "특별해약": "특별중도해지",
    "무료": "면제", "월급": "급여", "공휴일": "휴일", "일요일": "주말", "토요일": "주말",
    "허락": "승인", "처음": "신규", "최초": "신규", "구좌": "계좌", "해약": "해지",
    "하루": "1일", "매일": "1일", "매달": "매월", "마지막": "최종", "교체": "변경", "바꾸": "변경",
}
_WORDS = re.compile("[가-힣a-z0-9]+")
_PARTICLE = re.compile(
    r"(.{2,}?)(?:으로부터|에서부터|이라면|이라고|이라도|에서는|에서도|까지는|부터는|이랑|인가요|"
    r"마다|예요|이에요|으로|에게|에서|부터|까지|하고|이라|이면|이죠|이요|에도|에는|이나|랑|"
    r"[은는이가을를에의도만와과로요])$"
)
_COMMON = set("""
상품 적금 예금 통장 은행 고객 계좌 개인 본인 신규 가입 거래 이체 해지 만기 기간 우대 대상 조건
이율 이자 금액 내용 혜택 방법 신청 한도 기준 실적 제한 가능 확인 인정 지급 적용 자동 입금
추천 비교 가입대상 가입조건 우대이율 우대조건 우대대상 중도해지 최종 범위 이용 등록 개설 납입 1일 매월 추가 매년
""".split())
_FILLER = set("""
어떻게 언제 어디 누구 누가 어떤 얼마 얼마나 무엇 무슨 어디서 언제까지 언제부터 어디까지
되나요 돼요 되죠 있어요 있나요 알려줘 알려주세요 궁금해요 가능한가요 가능한지 자세히 관련
경우 때마다 대해 대한 저도 저희 사람 다른 해당 여러 이번 다음 그냥 그대로 그럼 하나 같이 모두
전부 정확히 설명 부분 그런 가능한 필요 때문 정도 아직 전에 이후 부터 까지 으로 에서 횟수 건수
""".split())
_PREDICATE = re.compile(r"(.{2,}?)(?:하|해|할|되|받)(?:면|면요|려면|도|도요|나요|는|는지|고|죠|야)?$")
_ENDING = re.compile(r"(?:요|죠|인지|는지|는데|인데|려면|줄래|[면고던야둔을는길울온져워어아와])$")
_NON_NOUN = re.compile(r"\d|[다나히탈들여한워고으도]$|^(?:하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|군데)$")
_UNIT = re.compile(r"(?:몇)?(?:명|날|달|돈|것|앱|곳|건|회|번|개|좌|개월)(?:부터|까지|에서|은|는|이|에|도|만)?")


def _normalize(s):
    s = "".join(_WORDS.findall(s.lower()))
    for word, equivalent in _EQUIVALENTS.items():
        s = s.replace(word, equivalent)
    return s


# A compound that names a field is more specific than its component words.
# Match it even if the user or the PDF inserts spaces between the words.
_FIELDS = {_normalize(h) for h in _HEADINGS if len(h) >= 4} | {
    "급여이체", "우대", "이벤트", "수수료", "증빙서류",
}


def _query(question, product, bank):
    for name in (product, bank, bank.removeprefix("BNK")):
        if not name:
            continue
        question = re.sub(r"\s*".join(map(re.escape, key(name))), " ", question, flags=re.I)
    terms, focus = set(), set()
    words = _WORDS.findall(question.lower())
    for token in words:
        stem = _PARTICLE.sub(r"\1", token)
        if token.endswith("한도"):
            stem = token
        elif match := _PREDICATE.fullmatch(stem):
            stem = match[1]
        elif _ENDING.search(token) and (stem == token or token.endswith("요") and stem == token[:-1]):
            continue
        if len(stem) < 2 or token in _FILLER or stem in _FILLER or _UNIT.fullmatch(stem):
            continue
        term = _normalize(stem)
        terms.add(term)
        if token == words[-1] or token.endswith(("은", "는", "이", "가", "을", "를", "로", "에서")):
            focus.add(term)
    compact = _normalize(question)
    required = {field for field in _FIELDS if field in compact}
    terms.update(required)
    return terms, focus | required, key(question)


def _has_detail(question, value):
    # A subject match alone cannot answer a request for a particular quantity.
    count = re.search(r"몇(번|회|명|건|개월|개|곳|좌|일|년)|횟수", question)
    if count:
        unit = count[1] or "회"
        units = {"번": "회|건|번", "회": "회|건", "개": "개|계좌|좌|건"}.get(unit, unit)
        if not re.search(rf"\d+(?:{units})|제한없|무제한", value):
            return False
    if "언제" in question and not re.search(
            r"\d+[년월일시]|영업일|기한|매달|까지|시점|시작|시간|당일|익일|다음달|\d{4}[./-]",
            re.sub(r"\([^()]*현재[^()]*\)", "", value)):
        return False
    if re.search(r"몇(?:퍼센트|%)|금리|이율", question) and not re.search(r"%|이율|금리", value):
        return False
    if re.search(r"몇(?:퍼센트|%)|(?:금리|이율)[가는은이]?얼마", question) and "%" not in value:
        return False
    if "얼마" in question and "얼마나" not in question and not re.search(r"\d|제한없|면제", value):
        return False
    if re.search(r"\d+[천만억]*원", question) and "원" not in value:
        return False
    if "서류" in question and not re.search(r"서류|증빙|증명|확인서|신분증", value):
        return False
    return True


def find(bank, docs, product, question) -> list[Clause]:
    """Return only well-supported extracts, never a nearest unrelated passage."""
    if not product or not question or not bank or not key(product):
        return []
    terms, focus, query = _query(question, product, bank)
    if not terms - _COMMON:
        return []
    pages = _pages(bank, docs, product)
    if not pages:
        return []
    ranked = []
    seen = set()
    for clause in _passages(pages):
        flat = key(clause.value)
        text = _normalize(flat)
        hits = {t for t in terms if t in text}
        if not hits - _COMMON or text in terms or not _has_detail(query, flat) or flat in seen:
            continue
        # A short term wholly inside another word (e.g. 입원 in 납입원금)
        # is insufficient evidence. Preserve compound prefixes and suffixes.
        words = [_normalize(w) for w in _WORDS.findall(clause.value.lower())]
        hits = {t for t in hits if t in _COMMON or len(t) >= 3 or
                any(w.startswith(t) or w.endswith(t) for w in words)}
        if not hits - _COMMON or (focus & _FIELDS) - hits:
            continue
        # An unmatched noun can completely change the requested benefit.
        # Disregard inflected verbs, adverbs and quantities as search anchors.
        missing = {t for t in terms - hits - _COMMON if not _NON_NOUN.search(t)}
        if missing and (focus & _FIELDS or missing & focus or len(missing) >= len(hits)
                        or any(len(t) >= 3 for t in missing)):
            continue
        seen.add(flat)
        # Prefer longer, specific phrases. A heading breaks ties but must
        # never outweigh an additional matched condition in the body.
        score = sum(4 if t in _COMMON else 10 * min(5, len(t)) for t in hits)
        if re.search(r"총\d+회|\d+회(?:이내|까지|한도)", flat) and re.search(r"몇(?:회|번)|횟수", query):
            score += 10
        heading = _normalize(clause.label)
        score += int(any(t in heading for t in hits - _COMMON))
        ranked.append((score, clause))
    ranked.sort(key=lambda p: -p[0])
    if not ranked:
        return []
    best, first = ranked[0]
    if any(score == best and other.label == first.label for score, other in ranked[1:]):
        return []
    return [clause for score, clause in ranked[:5] if score >= best * 0.6]

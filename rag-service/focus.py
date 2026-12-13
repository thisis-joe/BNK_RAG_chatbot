"""Choose a complete item inside an already verified long disclosure row."""
import re

from clause_index import key
from fine_passages import _complete, _clean, _normalize, _query, _COMMON, _FILLER


def terms(question):
    words, _, _ = _query(question, "", "")
    ignored = _COMMON | _FILLER | {"처음", "하나", "자동", "기본", "평균", "제공", "개월",
                                    "마지막", "오늘", "다시", "관련", "특별", "그대로", "조건별"}
    return {t for t in words - ignored if t.isalpha() and len(t) >= 2}


def _items(block):
    # Only sibling headings at the start of a line can end a benefit.
    for marker in (r"[①-⑳]", r"\(\d+\)", r"[가나다라마바사아자차카타파하]\.", r"■", r"▣"):
        cuts = [m.start() for m in re.finditer(rf"(?m)^[ \t]*{marker}(?!\s*(?:단,|다만|※|예외))", block)]
        if len(cuts) >= 2:
            for start, end in zip(cuts, cuts[1:] + [len(block)]):
                yield block[start:end].strip()
            return


def excerpt(row, question):
    """Quotes are for inspection, never assertions of eligibility or a computed rate."""
    if row.topic not in {"우대금리", "수수료", "재예치", "입금제한", "가입제한", "가입대상",
                         "거래제한", "일부 인출", "특별중도해지", "서류", "이자지급", "목표금액"}:
        return None
    block = row.value
    # An otherwise valid row can name the other bank's ATM network.
    # Leave that row in the evidence panel under the original bank filter.
    other = "경남" if row.spans[0].row.institution == "BNK부산은행" else "부산"
    if any(w in key(block).lower() for w in (other + "은행", other + "뱅크", "bnk" + other)):
        return None
    if key(block) not in key("".join(s.text for s in row.spans)):
        return None
    if len(_clean(block)) <= 350 and _complete(row.label, _clean(block), 350):
        return _clean(block)
    focus = terms(question)
    if not focus:
        return None
    items = []
    for item in _items(block):
        head = _normalize(item.splitlines()[0])
        matched = [term for term in focus if term in head]
        if not matched:
            continue
        items.append((sum(map(len, matched)), item))
    items.sort(key=lambda p: -p[0])
    if not items or (len(items) > 1 and items[0][0] == items[1][0]):
        return None
    _, selected = items[0]
    text = _clean(selected)
    if not _complete(row.label, text, 350):
        return None
    # Global restrictions can be printed above or below the selected item.
    # Preserve each complete note. Reject an ambiguous cross-reference.
    outside = block.replace(selected, "\n", 1)
    if re.search(r"단,|다만|예외|참조|상기|아래와같", key(outside)):
        return None
    excerpts = [text]
    notes = re.split(r"(?m)(?=^[ \t]*[☞※▣■①-⑳])", outside)
    for part in notes:
        note = _clean(part)
        if note and any(w in key(note) for w in ("중도해지", "중복적용", "모든우대", "만기해지시")):
            if not note.startswith(("☞", "※", "■", "▣")) or not _complete("", note):
                return None
            if note not in excerpts:
                excerpts.append(note)
    if sum(map(len, excerpts)) > 420:
        return None
    return "”\n“".join(excerpts)

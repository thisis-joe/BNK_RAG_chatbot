"""Parse the units and table layouts of the disclosures, never the user's words."""
from __future__ import annotations

import re

from clause_index import key


PERIOD = r"(\d+)(개월|년)"
RANGE = re.compile(PERIOD + r"(?:이상[,~]?|~)" + PERIOD + r"(미만|이하|이내)?")


def months(value, unit):
    return int(value) * (12 if unit == "년" else 1)


def period_range(text):
    match = RANGE.fullmatch(text)
    if match:
        return months(*match.groups()[:2]), months(*match.groups()[2:4]) - int(match[5] == "미만")
    return None


def available_periods(rows):
    """Return contract months only for unambiguous ranges and discrete lists."""
    if "가입기간" not in rows:
        return set()
    text = key(rows["가입기간"].value).lstrip("▣■")
    text = re.sub(r"\(?(?:월단위(?:또는일단위)?|월또는일단위|일단위)(?:가입가능)?\)?$", "", text)
    limits = period_range(text)
    if limits and 0 < limits[0] <= limits[1] <= 1200:
        return set(range(limits[0], limits[1] + 1))
    if re.fullmatch(r"\d+(?:개월|년)제?(?:[,/]\d+(?:개월|년)제?)*", text):
        return {months(*pair) for pair in re.findall(PERIOD, text)}
    return set()


def feature_minimum(rows):
    if "상품특징" not in rows:
        return None
    terms = available_periods(rows)
    features = key(rows["상품특징"].value)
    match = re.search(PERIOD + r"이상[,~]?\d+(?:년|개월)이내", features)
    return months(*match.groups()) if terms and match and months(*match.groups()) != min(terms) else None


WON = r"(\d[\d,]*)(천만|백만|만|천|억)?원"
MULTIPLIER = {None: 1, "천": 1000, "만": 10000, "백만": 1000000, "천만": 10000000, "억": 100000000}


def won(value, unit):
    return int(value.replace(",", "")) * MULTIPLIER[unit]


def amount_fits(text, amount, term):
    """Conservative allowlist. A monthly cap, per-transfer unit and total cap differ."""
    s = key(text).lstrip("▣■")
    s = s.replace(",", "")
    cap = re.search(r"■월별저축한도" + WON + "이내$", s)
    if cap:
        if amount > won(*cap.groups()):
            return False
        s = s[:cap.start()]
    total = re.search(r"\(총적립한도는최고" + WON + r"\)", s)
    if total:
        if not term or amount * term > won(*total.groups()):
            return False
        s = s.replace(total[0], "")
    unit = re.search(r"(\d*)(천|만)?원단위", s)
    if unit and (not won(unit[1] or "1", unit[2]) or amount % won(unit[1] or "1", unit[2])):
        return False
    s = re.sub(r"\d*(?:천|만)?원단위(?:가입가능)?", "", s)
    count = re.search(r"가입기간내저축횟수(\d+)회이내만기일전일까지입금가능", s)
    if count:
        if term and term > int(count[1]):
            return False
        s = s.replace(count[0], "")
    s = re.sub(r"[()]|[.]$|최고가입금액제한없음|제한없음|월적립한도", "", s)
    s = re.sub(r"^(?:매월|월|고객당)?(?:최소|최저)?", "", s)
    lower = re.fullmatch(WON + r"(?:이상|부터)", s)
    if lower:
        return amount >= won(*lower.groups())
    both = re.fullmatch(WON + r"(?:이상~?|~)(?:최고|최대|월)?" + WON + "(?:이하|이내)?", s)
    return bool(both and won(both[1], both[2]) <= amount <= won(both[3], both[4]))


def _rate(label):
    match = re.fullmatch(r"연?(\d+(?:\.\d+)?)%?", label)
    if not match:
        raise ValueError("unknown rate cell")
    return "연 " + match[1] + "%"


def _cells(lines):
    """Read transposed or vertical tables. Reject unmatched rows/columns."""
    if "연이율" in lines:
        while lines:
            if lines.pop(0) != "계약기간":
                raise ValueError("missing header")
            stop = lines.index("연이율")
            labels = lines[:stop]
            del lines[:stop + 1]
            for label in labels:
                yield label, _rate(lines.pop(0))
        return
    pair = lines[:2] == ["만기지급식", "월이자지급식"]
    if pair:
        del lines[:2]
    while lines:
        label = lines.pop(0)
        if pair:
            yield label, f"만기 {_rate(lines.pop(0))}, 월이자 {_rate(lines.pop(0))}"
        elif lines[0] == "만기일시지급식" and lines[2] == "월이자지급식":
            yield label, f"만기 {_rate(lines[1])}, 월이자 {_rate(lines[3])}"
            del lines[:4]
        else:
            yield label, _rate(lines.pop(0))


def basic_rate(rows, term):
    """Render only a complete, ordered table with an annual unit and matching term."""
    text = rows["기본금리"].value
    if term not in available_periods(rows):
        return None
    normalized = key(text)
    if not ("연%" in normalized or "연이율" in normalized or re.search(r"연\d+(?:\.\d+)?%", normalized)):
        return None
    note = ""
    lines = [key(line) for line in text.splitlines() if line.strip()]
    if "※" in text:
        idx = next((i for i, line in enumerate(lines) if line.startswith("※")), None)
        if idx is None:
            return None
        if "고시" in lines[idx] and "신규" in lines[idx]:
            lines.pop(idx)
        else:
            note = " ".join(text[text.index("※"):].split())
            lines = lines[:idx]
    if len(note) > 155 or any("※" in line for line in lines):
        return None
    # Preserve any additional qualification. Never treat a footnote as a rate row.
    while lines and not re.match(r"^\d+(개월|년)", lines[0]):
        if lines[:2] == ["만기지급식", "월이자지급식"] or (lines[0] == "계약기간" and "연이율" in lines):
            break
        header = lines.pop(0)
        if header not in {"(연%,세전)", "(연,세전)", "■기본이율", "계약기간", "가입기간", "구분", "기본이율", "정기적립식",
                          "▣신규가입일당시영업점및인터넷홈페이지에고시한", "계약기간별기본이율적용",
                          "▣신규가입일당시영업점및인터넷홈페이지에고시한계약기간별기본", "이율적용"}:
            return None
    try:
        cells = list(_cells("\n".join(lines).replace("~\n", "~").splitlines()))
    except (IndexError, ValueError):
        return None
    found = None
    previous = 0
    previous_end = 0
    for label, rate in cells:
        limits = period_range(label)
        if limits:
            low, high = limits
        elif match := re.fullmatch(PERIOD + r"(이상|제)?", label):
            low = months(match[1], match[2])
            high = 1200 if match[3] == "이상" else low
        else:
            return None
        if low <= max(previous, previous_end) or high < low:
            return None
        previous = low
        previous_end = 0 if label.endswith("이상") else high
        if low <= term:
            found = rate if term <= high else None
    if note.count("※") == 1 and note.startswith("※ 계약기간이 3년이상 5년 이내") and term < 36:
        note = ""
    if note.count("※") == 1 and "만기 후 이율적용" in note and "실제 일반정기적금은 6개월 이상부터 가입가능함" in note and term >= 6:
        note = ""
    if found:
        return f"{term}개월 공시 기준 {found}" + (f" · {note}" if note else "")
    return None

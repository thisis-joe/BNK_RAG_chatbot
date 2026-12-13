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
    period = rows["가입기간"]
    text = key(period.value).lstrip("▣■")
    if period.label == "가입금액및가입기간":
        cells = text.split("▣")
        if len(cells) != 2 or "원" not in cells[0]:
            return set()
        text = cells[1].partition("☞")[0]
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
    if type(amount) is not int or amount <= 0:
        return False
    s = key(text).lstrip("▣■")
    # Never turn a malformed thousands separator into a different number.
    if any(not re.fullmatch(r"\d{1,3}(?:,\d{3})+", n) for n in re.findall(r"\d[\d,]*,\d[\d,]*", s)):
        return False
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
    for unit in re.finditer(r"(\d*)(천|만)?원단위", s):
        step = won(unit[1] or "1", unit[2])
        if not step or amount % step:
            return False
    s = re.sub(r"\d*(?:천|만)?원단위(?:가입가능)?", "", s)
    count = re.search(r"가입기간내저축횟수(\d+)회이내만기일전일까지입금가능", s)
    if count:
        if term and term > int(count[1]):
            return False
        s = s.replace(count[0], "")
    s = re.sub(r"[()]|[.]$|최고가입금액제한없음|제한없음|월적립한도", "", s)
    s = re.sub(r"^(?:매월|월|월별)?(?:고객당)?(?:최소|최저)?", "", s)
    lower = re.fullmatch(WON + r"(?:이상|부터)", s)
    if lower:
        return amount >= won(*lower.groups())
    both = re.fullmatch(WON + r"(?:이상~?|~)(?:최고|최대|월)?" + WON + "(?:이하|이내)?", s)
    return bool(both and won(both[1], both[2]) <= amount <= won(both[3], both[4]))


RATE = r"\d+(?:\.\d+)?"
COLUMNS = {"계약기간", "가입기간", "구분", "저축기간"}
UNITS = {"(연%,세전)", "(연이율,세전)", "연이율(%)", "연이율(%),세전", "기본이율(단위:%,기준:세전,연이율)"}
NOTICE = re.compile(r"(?:※)?(?:기본이율은)?신규(?:가입)?일(?:당시)?영업점및인터넷홈페이지에고시한"
                    r"(?:계약기간별)?(?:기본이율|기본금리|이율)(?:적용|을적용코자함)")


def _rate(cell, annual):
    match = re.fullmatch(r"(연)?(" + RATE + r")(%)?", cell)
    if not match or not (annual or match[1] and match[3]):
        raise ValueError("unverified annual rate or unit")
    return "연 " + match[2] + "%"


def _cells(lines, annual):
    """Validate the entire table, including cells outside the requested term."""
    if lines[:3] == ["구분", "기본이율", "정기적립식"] and "자유적립식" in lines:
        split = lines.index("자유적립식")
        regular = _cells(lines[3:split], annual)
        flexible = _cells(lines[split+1:], annual)
        for (term, a), (other, b) in zip(regular, flexible, strict=True):
            if term != other:
                raise ValueError("inconsistent payment periods")
            yield term, f"정기적립식 {a}, 자유적립식 {b}"
        return
    if lines[:4] == ["만기일시지급식", "기본이율", "월이자지급식", "기본이율"]:
        del lines[:4]
        while lines:
            label, maturity, monthly_label, monthly = lines[:4]
            if label != monthly_label:
                raise ValueError("payment columns cover different periods")
            yield label, f"만기 {_rate(maturity, annual)}, 월이자 {_rate(monthly, annual)}"
            del lines[:4]
        return
    if lines[:4] == ["계약기간", "기본이율", "우대이율", "최대이율"]:
        del lines[:4]
        while lines:
            label, base, bonus, ceiling = lines[:4]
            _rate(bonus, annual)
            _rate(ceiling, annual)
            yield label, _rate(base, annual)
            del lines[:4]
        return
    if lines and lines[0] in COLUMNS and len(lines) > 2 and re.match(PERIOD, lines[1]) and (
            "연이율" in lines or "기본이율" in lines):
        # Horizontal layout, occasionally repeated for a second group of terms.
        while lines:
            if lines.pop(0) not in COLUMNS:
                raise ValueError("missing period header")
            stop = next((i for i, s in enumerate(lines) if s in {"연이율", "기본이율"}), 0)
            if not stop:
                raise ValueError("missing rate header")
            labels, header = lines[:stop], lines[stop]
            del lines[:stop + 1]
            for label in labels:
                cell = lines.pop(0)
                yield label, _rate(cell, annual or (header == "연이율" and cell.endswith("%")))
        return
    # Two adjacent blocks of (term, rate) are extracted in reading order.
    if lines[:4] == ["구분", "기본이율"] * 2:
        lines = lines[4:]
        if len(lines) % 4:
            raise ValueError("unequal rate columns")
        lines = [s for col in (0, 2) for i in range(col, len(lines), 4) for s in lines[i:i+2]]
    while lines and lines[0] in COLUMNS | {"기본이율", "이율"} | UNITS:
        lines.pop(0)
    pair = lines[:2] == ["만기지급식", "월이자지급식"]
    if pair:
        del lines[:2]
    while lines:
        if len(lines) > 2 and lines[0] in COLUMNS and lines[1] == "기본이율" and not pair:
            del lines[:2]
        label = lines.pop(0).removesuffix("(동일금리)")
        if pair:
            yield label, f"만기 {_rate(lines.pop(0), annual)}, 월이자 {_rate(lines.pop(0), annual)}"
        elif lines[0] == "만기일시지급식" and lines[2] == "월이자지급식":
            yield label, f"만기 {_rate(lines[1], annual)}, 월이자 {_rate(lines[3], annual)}"
            del lines[:4]
        else:
            yield label, _rate(lines.pop(0), annual)


def _table(text):
    """Separate known publication boilerplate from qualifications. Fail closed
    for an unrecognized preamble, an embedded note or a missing annual unit."""
    raw = [line.strip() for line in text.splitlines() if line.strip()]
    lines = [key(line).lstrip("▣■□\uf06d") for line in raw]
    annual = False
    basis = ""
    while lines:
        if lines[0] == "기본이율":
            lines.pop(0)
        elif lines[0] in UNITS | {"(연,세전)"}:
            if lines[0] == "(연,세전)" and any(re.fullmatch(r"연?" + RATE, s) for s in lines):
                raise ValueError("missing percent unit")
            annual = True
            lines.pop(0)
        elif NOTICE.fullmatch(lines[0]):
            lines.pop(0)
        elif len(lines) > 1 and NOTICE.fullmatch(lines[0] + lines[1]):
            del lines[:2]
        elif re.fullmatch(r"※신규일당시영업점및인터넷홈페이지에고시한가입기간별일반정기예금\(만기일시지급식\)기본이율적용", lines[0]):
            basis = "일반정기예금 만기일시지급식 기준"
            lines.pop(0)
        else:
            break
    note = ""
    idx = next((i for i, line in enumerate(lines) if line.startswith("※")), None)
    if idx is not None:
        tail = lines[idx:]
        if not NOTICE.fullmatch("".join(tail)):
            if any(re.fullmatch(r"(?:연)?" + RATE + "%?", s) or re.match(PERIOD, s) for s in tail):
                raise ValueError("unparsed table after note")
            note = " ".join(raw[-len(tail):])
        lines = lines[:idx]
    if len(note) > 155 or any("※" in line for line in lines):
        raise ValueError("unresolved qualification")
    # Restore wrapped interval labels before checking column counts.
    normalized = re.sub(r"(이상,?|~)\n(?=\d+(?:개월|년)(?:미만|이하|이내))", r"\1", "\n".join(lines))
    lines = normalized.splitlines()
    annual |= any(s in UNITS for s in lines[:3])
    if lines[:2] == ["구분", "기본이율"] and len(lines) > 2:
        if lines[2] in {"정기적립식", "자유적립식", "고정금리"} and "자유적립식" not in lines[3:]:
            basis = lines.pop(2)
            del lines[:2]
    return lines, annual, (basis + " " + note).strip()


def _inline(lines, term, annual):
    """Standalone rate or explicit period-rate pairs, with no other columns."""
    text = ",".join(lines).removeprefix("기본이율:")
    if match := re.fullmatch(r"(연" + RATE + r"%)(\(\d{4}\.\d{1,2}\.\d{1,2}기준\))?", text):
        return [(f"{term}개월", _rate(match[1], annual) + (match[2] or ""))]
    pairs = []
    for cell in text.split(","):
        cell = re.sub(r"^기본이율\((\d+(?:개월|년)제?)기준\):", r"\1", cell)
        match = re.fullmatch(r"(\d+(?:개월|년)제?)(연" + RATE + "%)", cell)
        if not match:
            return None
        pairs.append((match[1], _rate(match[2], annual)))
    return pairs


def basic_rate(rows, term):
    """Only quote an annual rate for a verified contractual period."""
    if type(term) is not int or term <= 0 or term not in available_periods(rows):
        return None
    try:
        lines, annual, note = _table(rows["기본금리"].value)
        cells = _inline(lines, term, annual) or list(_cells(lines, annual))
    except (IndexError, ValueError):
        return None
    found = None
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
        if low <= previous_end or high < low:
            return None
        # Lower-bound-only bands end at the next lower bound.
        previous_end = low if label.endswith("이상") else high
        if low <= term:
            found = rate if term <= high else None
    if note and any(token in key(note) for token in ("제외", "미적용", "적용불가", "가입불가", "적용하지않")):
        return None
    if found:
        return f"{term}개월 공시 기준 {found}" + (f" · {note}" if note else "")
    return None

"""Extract exact amounts from a savings conversation. Never parse disclosure rows here."""
from dataclasses import dataclass
from decimal import Decimal
import re

NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
KO = {"조": 10**12, "억": 10**8, "만": 10**4, "": 1}
SMALL = {"천": 1000, "백": 100, "십": 10, "": 1}
EN = {"thousand": 1000, "million": 10**6, "billion": 10**9, "trillion": 10**12}
TERM = re.compile(rf"({NUMBER})\s*([천백십]?)\s*([조억만]?)")
GROUP = rf"{NUMBER}\s*(?:[천백십]\s*[조억만]?|[조억만])"
TOKEN = re.compile(
    rf"(?<![\d.,])(?P<prefix>₩|krw\s*)?(?P<amount>(?:{GROUP})(?:\s*{GROUP})*(?:\s*{NUMBER}(?=\s*원))?|{NUMBER})"
    r"(?:\s*(?P<unit>million|billion|trillion|thousand)\b)?(?:\s*(?P<currency>원|krw\b|won\b))?",
    re.I)
FOREIGN = re.compile(r"[$€£¥]|달러|엔화|유로|위안|\b(?:usd|jpy|eur|dollars?|yen|euros?)\b", re.I)


@dataclass(frozen=True)
class Amount:
    start: int
    end: int
    value: int
    currency_known: bool


def _value(raw, scale):
    if len(raw) > 48:
        raise ValueError("amount too long")
    # Within a group (e.g. 3천 250만) the final large scale applies to
    # the whole coefficient. Both orders must strictly decrease.
    total = group = Decimal(0)
    limit, previous = 10**18, 10**18
    for m in TERM.finditer(raw):
        small, big = SMALL[m[2]], KO[m[3]]
        part = Decimal(m[1].replace(",", "")) * small
        if small >= previous or part >= previous or scale and (m[2] or m[3]):
            raise ValueError("ambiguous group")
        group += part
        previous = small
        if m[3]:
            if big >= limit or group * big >= limit:
                raise ValueError("ambiguous scale")
            total += group * big
            limit, previous, group = big, 10**18, Decimal(0)
    if group >= limit:
        raise ValueError("overlapping group")
    total += group
    total *= EN.get(scale, 1)
    if total <= 0 or total >= 10**18 or total != int(total):
        raise ValueError("not a positive whole amount")
    return int(total)


def extract(text):
    """Reject incomplete groups as a whole. Exclude periods, age and menu numbers."""
    result = []
    for m in TOKEN.finditer(text):
        raw = m["amount"]
        known = bool(m["currency"] or m["prefix"])
        if not known and not m["unit"] and not re.search("[천백십조억만]", raw):
            continue
        if text[:m.start()].endswith(("-", "−")) or not known and re.match(r"\s*(?:[천백십조억만]\s*원)", text[m.end():]):
            raise ValueError("incomplete amount")
        if not known and re.search(r"[억조].*[천백십]$", raw):
            raise ValueError("incomplete low group")
        if not known and raw.endswith("만") and text[m.end():].startswith(("기", "료", "세")):
            continue
        result.append(Amount(m.start(), m.end(), _value(raw, (m["unit"] or "").lower()),
                             known or bool(re.search("[천백십조억만]", raw))))
    return result

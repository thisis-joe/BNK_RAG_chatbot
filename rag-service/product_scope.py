"""Bind a mention to the longest unique product name in the selected bank's catalogue."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import re

from dialog_state import plain


@dataclass(frozen=True)
class Resolution:
    products: tuple[str, ...]
    remainder: str
    clarify: bool = False


FAMILIES = {"정기예금", "정기적금", "보통예금", "저축예금", "자유적금", "당좌예금", "입출금통장", "적금", "예금", "통장"}


@lru_cache(maxsize=8)
def vocabulary(names):
    # Never strip a product qualifier such as 외화, a sales series, or a number.
    # Only a bank prefix and parenthesized translations may be omitted.
    choices = defaultdict(set)
    exact = defaultdict(set)
    for name in names:
        full = plain(name)
        if not full:
            continue
        exact[full].add(name)
        title = re.sub(r"^\s*\(상품설명서\)\s*", "", name)
        for form in (title, re.sub(r"\([a-zA-Z]+\)", "", title)):
            key = plain(form)
            short = re.sub(r"^(?:bnk)?(?:부산은행|경남은행)|^bnk", "", key)
            if key not in FAMILIES:
                choices[key].add(name)
            if short not in FAMILIES and len(short) >= 4:
                choices[short].add(name)
    choices.update(exact)
    return tuple((key, tuple(sorted(products))) for key, products in choices.items() if key)


def resolve(question, docs, previous=()):
    rows = docs
    if "title" in docs:
        rows = docs[~docs.title.fillna("").str.contains("특약|약관", regex=True)]
    names = tuple(sorted(rows.product_name.dropna().unique()))
    # Preserve character positions so amounts embedded in a product never set a slot.
    positions = [i for i, char in enumerate(question) if plain(char)]
    text = plain(question)
    spans = []
    for key, products in vocabulary(names):
        start = text.find(key)
        while start >= 0:
            spans.append((start, -len(key), key, products))
            start = text.find(key, start + len(key))
    end = 0
    names, remainder = [], list(question)
    for start, negative, key, products in sorted(spans):
        if start < end:
            continue
        if len(products) != 1:
            return Resolution((), question, True)
        name = products[0]
        if key in FAMILIES:
            if previous and name not in previous and text[start-negative:].startswith(("기준", "으로계산", "유형", "분류")):
                # A deposit type inside a comparison is not a new named product.
                continue
            # An unknown attached qualifier can denote a different contract.
            before = question[:positions[start]]
            if before and before[-1].isalnum() and not before.endswith(
                    ("과", "와", "랑", "하고", "또는", "은행", "안녕", "안녕하세요", "그럼", "저는", "일반", "이제")):
                return Resolution((), question, True)
        if name not in names:
            names.append(name)
        end = start - negative
        for k in range(positions[start], positions[end-1] + 1):
            remainder[k] = " "
    return Resolution(tuple(names), "".join(remainder))

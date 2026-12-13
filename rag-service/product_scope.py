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
        translated = re.sub(r"\([a-zA-Z]+\)", "", title)
        spoken = re.sub(r"dream", "드림", translated, flags=re.I)
        spoken = re.sub(r"^the", "더", spoken, flags=re.I)
        abbreviation = re.search(r"\(([A-Z]{2,5})\)$", title)
        if abbreviation:
            code = abbreviation[1].lower()
            # A code also used in another contract's name is not unique.
            choices[code].update(n for n in names if code in plain(n))
        for form in (title, translated, spoken):
            key = plain(form)
            short = re.sub(r"^(?:bnk)?(?:부산은행|경남은행)|^bnk", "", key)
            if key not in FAMILIES:
                choices[key].add(name)
            if short not in FAMILIES and len(short) >= 4:
                choices[short].add(name)
    choices.update(exact)
    return tuple((key, tuple(sorted(products))) for key, products in choices.items() if key)


def catalog_names(docs):
    if "title" not in docs:
        return tuple(sorted(docs.product_name.dropna().unique()))
    title = docs.title.fillna("")
    primary = ~title.str.contains("특약|약관")
    described = set(docs.loc[primary & title.str.contains(r"상품설명서 p\d+-\d+$"), "product_name"].dropna())
    keys = {plain(name) for name in described}
    # A title lacking a document type can be a supplement. Do not merge its
    # pages into an explicitly labelled disclosure with the same spelling.
    names = described | {n for n in docs.loc[primary, "product_name"].dropna() if plain(n) not in keys}
    aliases = dict(vocabulary(tuple(sorted(names))))
    for name, heading in docs.loc[~primary, ["product_name", "title"]].itertuples(index=False, name=None):
        if (isinstance(name, str) and plain(name) not in aliases and len(plain(name)) >= 4
                and re.fullmatch(r"BNK(?:경남|부산)은행 " + re.escape(name) + r" 특약 p\d+-\d+", heading)
                and re.fullmatch(r"[가-힣A-Za-z0-9 ]+", name)):
            names.add(name)
    return tuple(sorted(names))


def disclosure_aliases(docs, names):
    """An abbreviated filename may omit the deposit type shown on its cover."""
    if not {"title", "content"}.issubset(docs):
        return {}
    covers = docs[docs.title.fillna("").str.endswith("상품설명서 p1-1")]
    aliases = defaultdict(set)
    for name, content in covers[["product_name", "content"]].itertuples(index=False, name=None):
        if name not in names or not isinstance(content, str) or len(plain(name)) < 4:
            continue
        header, _, body = content.partition("\n\n")
        if f"[상품명] {name}" not in header.splitlines():
            continue
        for line in body[:500].splitlines():
            title = plain(line)
            if title.endswith("상품설명서"):
                form = title.removesuffix("상품설명서")
                if form.startswith(plain(name)) and form[len(plain(name)):] in FAMILIES:
                    aliases[form].add(name)
    return {k: tuple(sorted(v)) for k, v in aliases.items()}


def resolve(question, docs, previous=()):
    names = catalog_names(docs)
    # Preserve character positions so amounts embedded in a product never set a slot.
    positions = [i for i, char in enumerate(question) if plain(char)]
    text = plain(question)
    spans = []
    options = dict(vocabulary(names))
    for alias, choices in disclosure_aliases(docs, names).items():
        if alias in options:
            # Never hide a second explicitly labelled disclosure.
            others = docs[docs.product_name.isin(options[alias])].title
            if others.str.contains("상품설명서", na=False).any():
                choices = tuple(sorted(set(choices) | set(options[alias])))
        options[alias] = choices
    for key, products in options.items():
        start = text.find(key)
        while start >= 0:
            if key.isascii() and key.isalpha() and (
                    re.search("[a-z0-9]$", text[:start]) or re.match("[a-z0-9]", text[start+len(key):])):
                start = text.find(key, start + len(key))
                continue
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

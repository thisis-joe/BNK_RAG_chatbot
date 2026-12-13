"""Search complete public passages. Cache only the bank's disclosure snapshot."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math
import re

from clause_index import Clause, SOURCE, key
import fine_passages as fine


def articles(text):
    # A reference to another article in the middle of a sentence is not a cut.
    heading = re.compile(r"(?m)^[ \t]*제\s*\d+\s*조(?:의\d+)?[ \t]*(?:\(([^)\n]+)\)|([가-힣][^\n]{1,25}))\s*$")
    text = re.split(r"(?m)^[ \t]*\(?[ \t]*부[ \t]*칙[ \t]*\)?[ \t]*$", text, 1)[0]
    matches = list(heading.finditer(text))
    for i, m in enumerate(matches):
        end = matches[i+1].start() if i+1 < len(matches) else len(text)
        yield key(m[1] or m[2]), m.start(), end


@dataclass(frozen=True)
class Entry:
    clause: Clause
    supplement: bool
    text: str


def normalize(s):
    return fine._normalize(s.replace("평잔", "평균잔액").replace("월급", "급여"))


@lru_cache(maxsize=2)
def build(columns, rows):
    groups = defaultdict(list)
    for row in rows:
        if isinstance(row.product_name, str) and row.product_name:
            groups[row.product_name].append(row)
    entries = []
    postings = defaultdict(list)
    for product, group in groups.items():
        for supplement in (False, True):
            pages = fine.validated_pages(group, product, supplement)
            if not pages:
                continue
            parts = articles if supplement else fine._sections
            for clause in fine._passages(pages, parts, limit=580):
                # Never rank a source that cannot be rebuilt from contiguous spans.
                if key(clause.value) != key("".join(s.text for s in clause.spans)):
                    continue
                value = normalize(clause.value)
                for pair in {value[i:i+2] for i in range(len(value)-1)}:
                    postings[pair].append(len(entries))
                entries.append(Entry(clause, supplement, value))
    return entries, postings, len(groups)


def anchors(question):
    terms, _, _ = fine._query(question, "", "")
    # Match a noun even when followed by a colloquial predicate or particle.
    terms |= {normalize(fine._PARTICLE.sub(r"\1", w)) for w in fine._WORDS.findall(question.lower()) if len(w) >= 3}
    skip = fine._FILLER | fine._COMMON | {"지금", "이번", "사람", "관련", "예정", "경남", "부산",
        "영업점", "모바일", "비대면", "인터넷", "개인", "고객님", "특약", "약관", "설명서", "가입일",
        "납입액", "개월", "제한없음", "있을", "달라", "알려", "경우", "해당", "해요", "가입기간", "금액",
        "정해진", "정한", "어느", "정도", "기존", "하나", "때문", "나중", "달라", "신청", "변경", "다른", "단위"}
    for term in sorted(terms):
        if term.isalpha() and term not in skip:
            for n in range(min(len(term), 9), 1, -1):
                stem = term[:n]
                if stem in skip or stem in fine._FIELDS:
                    break
                yield stem


@dataclass(frozen=True)
class Hit:
    score: float
    entry: Entry
    terms: frozenset


def requests_terms(question):
    # "약관에 따르면" selects a source. "특약 신청" can be a feature in the disclosure.
    return bool(re.search(r"(?:약관|특약)(?:상|에|의|대로|기준|원문|제\d|을보|문구|내용)", key(question)))


def search(bank, docs, question, names=()):
    """Score throughout the bank before restricting the answer to a confirmed product."""
    if bank not in {"BNK부산은행", "BNK경남은행"} or docs.empty:
        return []
    selected = docs[(docs.institution == bank) & (docs.source == SOURCE)]
    entries, postings, count = build(tuple(selected.columns), tuple(selected.itertuples(index=False)))
    matches = defaultdict(dict)
    # Each matched concept counts once. Short stems need a word boundary.
    used = set()
    for term in sorted(set(anchors(question)), key=lambda t: (-len(t), t)):
        if any(term in other for other in used):
            continue
        hits = [i for i in postings.get(term[:2], ()) if term in entries[i].text]
        if len(term) == 2:
            hits = [i for i in hits if any(normalize(w).startswith(term)
                    for w in fine._WORDS.findall(entries[i].clause.value.lower()))]
        if not hits:
            continue
        products = {entries[i].clause.product for i in hits}
        if len(products) > max(3, count * 0.28):
            continue
        used.add(term)
        weight = min(len(term), 5) * math.log(1 + (count + 1) / (len(products) + 1))
        for i in hits:
            matches[i][term] = weight
    ranked = []
    requested = any(w in question for w in ("특약", "약관"))
    for i, terms in matches.items():
        entry = entries[i]
        score = sum(terms.values())
        if entry.supplement != requested:
            score *= .68
        if entry.clause.product in names:
            score *= 2
        ranked.append(Hit(score, entry, frozenset(terms)))
    return sorted(ranked, key=lambda h: -h.score)


def related(ranked, product, question):
    """A related quote alone never certifies individual eligibility or a rate."""
    own = [h for h in ranked if h.entry.clause.product == product]
    if not own:
        return None
    first = own[0]
    clause = first.entry.clause
    if len(first.terms) < 2:
        anchor = next(iter(first.terms))
        if len(anchor) < 4 or (first.entry.supplement and anchor not in normalize(clause.label)):
            return None
        if clause.topic in {"가입금액", "가입기간", "상품특징"}:
            return None
    # An OCR block spanning another section cannot be presented as one rule.
    if any(w in first.entry.text for w in ("은행이용자가유의", "금융소비자가유의", "분쟁조정신청")):
        return None
    if first.entry.supplement and any(s in question for s in ("상품설명서", "설명서에서")):
        return None
    if not first.entry.supplement and requests_terms(question):
        return None
    if len(own) > 1 and own[1].score == first.score and own[1].entry.text != first.entry.text:
        return None
    if "며칠" in question and not re.search(r"\d+일|영업일", key(first.entry.clause.value)):
        return None
    if not fine._has_detail(key(question), key(first.entry.clause.value)):
        return None
    return first.entry.clause


def feature_rows(bank, docs, question, family, candidates=()):
    """Rank exact descriptions, not incidental references in contract fine print."""
    from clause_index import index
    rows = []
    for name, topics in index(bank, docs).items():
        if family and family not in name or candidates and name not in candidates:
            continue
        if "폐지" in name or not (row := topics.get("상품특징")) or len(row.value) > 200:
            continue
        rows.append(row)
    if not rows:
        return []
    # Require distinctive words actually present in a feature description.
    # Multiple matches can be surfaced in the normal comparison UI.
    terms = sorted(set(anchors(question)), key=lambda t: (-len(t), t))
    texts = [normalize(row.value) for row in rows]
    scores = defaultdict(int)
    used = set()
    for term in terms:
        if any(term in other for other in used) or term in {"상품", "저축", "적립", "입출금", "예치", "우대", "자유",
                "자동", "등록", "목돈", "수신", "자금", "일정", "특별", "통해", "제공", "거치", "마련", "관리", "적합"}:
            continue
        matches = [i for i, body in enumerate(texts) if term in body]
        if len(matches) > 2:
            continue
        if len(term) == 2:
            matches = [i for i in matches if any(normalize(w).startswith(term) for w in
                       fine._WORDS.findall(rows[i].value.lower()))]
        if not matches:
            continue
        used.add(term)
        for i in matches:
            scores[i] += len(term)
    return [rows[i] for i in sorted(scores, key=lambda i: -scores[i])
            if scores[i] >= (2 if candidates else 4) and scores[i] == max(scores.values())]

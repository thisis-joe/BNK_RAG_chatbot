"""Ground the caller's confirmed products and topics in bank-scoped disclosures."""
from __future__ import annotations

import re
import pandas as pd

from clause_index import HEADINGS, index, key, rank
from clause_terms import amount_fits, available_periods, basic_rate, feature_minimum

DEFAULT = ["가입대상", "가입금액", "가입기간"]


def _eligible(text, age):
    # Do not assume a profession, benefits status, nationality, or an exact age.
    value = key(text).strip("▣■").removesuffix("(1인1계좌)")
    if value in {"제한없음", "실명의개인", "개인", "실명의개인및개인사업자", "개인고객"}:
        return True
    exact = re.fullmatch(r"만?(\d+)세?", key(str(age)))
    restriction = re.fullmatch(r"만(\d+)세(이상|이하)의?(?:실명의)?개인", value)
    if exact and restriction:
        years, limit = int(exact[1]), int(restriction[1])
        return years >= limit if restriction[2] == "이상" else years <= limit
    return False


def _candidates(catalog, slots, topics):
    monthly, lump, term = (slots.get(k) for k in ("monthly", "lump", "months"))
    kind = slots.get("kind") or ("적금" if monthly is not None else "예금" if lump is not None else None)
    amount = monthly if monthly is not None else lump
    if (monthly is not None and (lump is not None or kind != "적금")) or (lump is not None and kind != "예금"):
        return []
    choices = []
    for name, rows in catalog.items():
        if not all(t in rows for t in DEFAULT):
            continue
        if not name.endswith(("적금", "정기예금")) or (kind and not name.endswith(kind)):
            continue
        if any(word in name for word in ("외화", "특판", "전용", "퇴직", "폐지", "지수연동")):
            continue
        if "판매기간" in key(rows["가입대상"].spans[0].row.content):
            continue
        if not _eligible(rows["가입대상"].value, slots.get("age")):
            continue
        periods = available_periods(rows)
        if not periods or (term is not None and (term not in periods or term < (feature_minimum(rows) or 0))):
            continue
        if amount is not None and not amount_fits(rows["가입금액"].value, amount, term):
            continue
        choices.append(name)

    def rank(name):
        rows = catalog[name]
        verified = sum(_render(t, rows, slots)[2] for t in topics)
        return -verified, name not in {"정기예금", "정기적금"}, len(name), name

    return sorted(choices, key=rank)[:2]


def _clean(value):
    text = " ".join(value.split()).lstrip("▣■▪•▶ ")
    text = re.sub(r"\s*[▣▪•]\s*", " / ", text)
    text = text.replace("불 가", "불가").replace("가 능", "가능")
    text = re.sub(r"(\d) 개월", r"\1개월", text)
    return text.removeprefix("해 당 ").removeprefix("해당 ").replace("합하 여", "합하여").replace("보 호됩니다", "보호됩니다")


def _opening(value):
    """The full row is evidence. Closing-only channels never imply signup."""
    split = re.search(r"(?:[▣▪•,\-]\s*|\n\s*)해지\s*[:：]", value)
    opening, rest = (value[:split.start()], value[split.end():]) if split else (value, "")
    text = _clean(opening).removeprefix("- ")
    if not (text.startswith("신규") or "가입가능" in key(text)):
        return None
    # An unqualified note below the closing channel can apply to both.
    for note in re.split("(?=※)", rest)[1:]:
        if "해지" not in note:
            text += " " + _clean(note)
    return re.sub(r"^신규\s*[:：]\s*", "", text)


def _early(value):
    # Keep the formula, minimum, all time bands and both caps. Discard only the
    # illustration and its disclaimer, which are not terms of the contract.
    text = _clean(value).removeprefix("및 산출근거 ").lstrip("▣ /")
    if "중도해지 이율 계산 예시" in text and "위 그림은" in text:
        text = text.split("※ 위 그림은")[0].replace("(중도해지 이율 계산 예시)", "").strip()
        text = text.replace(" / 긴급 자금수요 등으로 중도해지할 경우 정기예금 중도해지이자율에 비해 회전식 정기예금이 유리할 수 있음", "")
        factors = re.findall(r"기본이율 x (\d+%) x 경과일수/계약일수", text)
        if len(factors) == 4 and "예치기간 이 율" in text:
            text = re.sub(r"기본이율 x (\d+%) x 경과일수/계약일수", r"\1", text)
            text = text.replace("예치기간 이 율", "기본이율 × 적용률 × 경과일수/계약일수. 예치기간별 적용률")
    text = text.replace("※ 적용율 가입기간 적용율", "가입기간별 적용률").replace("중도 해지이율", "중도해지이율")
    return text if len(text) <= 330 else None


def _render(topic, rows, slots):
    row = rows.get(topic)
    if row is None:
        return None, [], False
    term = slots.get("months")
    evidence = [row]
    text = _clean(row.value)
    minimum = feature_minimum(rows)
    if topic in {"가입기간", "상품특징", "기본금리"} and minimum:
        if topic != "기본금리" or term is None or term < minimum:
            period, feature = rows["가입기간"], rows["상품특징"]
            message = (f"설명서의 가입기간 표에는 {_clean(period.value)}, 상품특징에는 "
                       f"{minimum}개월 이상으로 적혀 있어 최소 기간은 은행 확인이 필요해요.")
            if topic == "상품특징":
                message = _clean(feature.value) + ". " + message
            if topic == "기본금리":
                message += " 이 기간의 기본금리는 확정하기 어려워요."
            return message, [period, feature], False
    if topic == "기본금리":
        if term is None:
            return None, [], False
        text = basic_rate(rows, term)
        if text:
            evidence.append(rows["가입기간"])
    elif topic == "우대금리":
        if len(text) > 165 or "%" not in text:
            # Prefer a complete conditional ceiling over a truncated list of
            # bonuses. Never turn a combined maximum into a basic rate.
            ceiling = re.search(r"최고우대(?:금리|이율)(\d+(?:\.\d+)?%p?)", key(row.value))
            if ceiling and "만기해지시제공되며,중도해지시에는제공하지않습니다" in key(row.value):
                text = (f"조건 충족 시 최고 {ceiling[1]}로, 만기 해지 시 제공되며 중도해지 시에는 제공되지 않아요. "
                        "세부 조건과 중복 적용 제한은 답변근거를 확인해 주세요.")
            else:
                text = None
    elif topic == "만기후이율":
        text = text.removeprefix("및 산출근거 ").lstrip("/ ")
    elif topic == "중도해지":
        text = _early(row.value)
    elif topic in {"재예치", "일부 인출"}:
        text = text.removeprefix("X ").removeprefix("O ")
        if (text.startswith("불가 ") and "가능" in text or text.startswith("가능 ") and "불가" in text):
            if not any(marker in text for marker in ("단,", "다만", "제외", "경우", "한해", "시에는")):
                return None, [], False
        if text.startswith("불가 이 ") and "불가합니다" in text:
            text = text[3:]
        if not any(word in text for word in ("불가", "가능", "없습니다", "있습니다")):
            text = None
    elif topic == "수수료" and row.label == "수수료우대":
        text = "우대 조건 · " + text
    elif topic == "가입방법" and row.label == "거래방법":
        text = _opening(row.value)
    elif topic == "가입대상" and text == "제한없음":
        text = "제한 없음"
    elif topic == "가입금액" and row.label in {"가입(월불입)금액", "월불입액"}:
        text = "월 불입액 " + text
    if text and text.count("(") > text.count(")"):
        return None, [], False
    if not text or len(text) > 330 or text.endswith(("단,", "다만,", "※", "~", "및", "(", "주1)")):
        return None, [], False
    return text, evidence, True


def answer(bank: str, docs: pd.DataFrame, products: list[str], topics: list[str],
           slots: dict, question: str) -> dict | None:
    """Question understanding belongs to the caller. Do not reclassify raw text here."""
    explore = not products and (slots.get("explore") or slots.get("compare"))
    if not products and not explore:
        return None
    slots = {k: v for k, v in slots.items() if v is not None}
    if not topics and not (explore or slots.get("compare") or len(products) == 2):
        return None
    catalog = index(bank, docs)
    names = list(dict.fromkeys(products))[:2] or _candidates(catalog, slots, topics)
    if not names:
        return dict(answer="공시에서 요청 조건을 함께 확인할 수 있는 후보를 찾지 못했어요.",
                    status="INSUFFICIENT_EVIDENCE", citations=[], products=[])
    fields = list(dict.fromkeys((DEFAULT if explore or not topics else []) + topics))
    # Do not cut the candidate set before resolving the requested products.
    # Only explicitly requested or selected products may supply evidence.
    candidates = list(rank(catalog, names, fields))
    selected = {name: {} for name in names}
    for row in candidates:
        if row.product in selected:
            selected[row.product][row.topic] = row
    catalog = selected
    lines = []
    complete = True
    if explore:
        conditions = []
        if "monthly" in slots:
            conditions.append(f"월 {slots['monthly']:,}원")
        if "lump" in slots:
            conditions.append(f"목돈 {slots['lump']:,}원")
        if "months" in slots:
            conditions.append(f"{slots['months']}개월")
        criteria = " · ".join(conditions) or "가입대상과 기간"
        lines.append(f"{criteria} 기준으로 공시에서 추린 후보예요. 현재 판매 여부는 은행에 확인해 주세요.")
    if slots.get("compare") and len(names) == 1:
        lines.append("확인할 수 있는 상품이 하나라 두 상품을 비교하기 어려워요.")
        complete = False
    if len(names) == 1:
        lines.append(names[0])
    citations = {}
    for topic in fields:
        if len(names) > 1:
            lines.append(topic if topic in HEADINGS or topic == "납입 지연" else "기타 조건")
        for name in names:
            value, evidence, verified = _render(topic, catalog.get(name, {}), slots)
            if topic == "기본금리" and not value and topic in catalog.get(name, {}) and "months" not in slots:
                value = "확인할 가입기간이 필요해요."
            complete &= verified
            label = name if len(names) > 1 else (topic if topic in HEADINGS or topic == "납입 지연" else "기타 조건")
            lines.append(f"{label} · {value or '공시에서 확인하지 못했어요.'}")
            for clause in evidence:
                for span in clause.spans:
                    citations[(span.row.id, span.start, span.end)] = span.citation()
    if "기본금리" in fields and slots.get("months") is None and any("기본금리" in catalog.get(n, {}) for n in names):
        lines.append("몇 개월 기준으로 기본금리를 확인할까요?")
    return dict(answer="\n".join(lines), status="OK" if complete else "INSUFFICIENT_EVIDENCE",
                citations=list(citations.values()), products=names)

"""Ground the caller's confirmed products and topics in bank-scoped disclosures."""
from __future__ import annotations

import re
import pandas as pd
import focus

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
    if kind == "병행":
        if not (monthly and lump):
            return []
        # Apply each budget and the common term to its own product class only.
        term_slots = {k: v for k, v in slots.items() if k not in ("monthly", "lump", "kind")}
        deposits = _candidates(catalog, dict(term_slots, kind="예금", lump=lump), topics)
        installments = _candidates(catalog, dict(term_slots, kind="적금", monthly=monthly), topics)
        return deposits[:1] + installments[:1] if deposits and installments else []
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
        if any(t in rows for t in ("판매기간", "판매한도", "특판", "입금제한", "입금한도", "가입통화", "목표금액")):
            continue
        if "가입제한" in rows and rows["가입제한"].label != "가입좌수":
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
    text = " ".join(value.split()).lstrip("▣■▪•▶□\uf06d ")
    text = re.sub(r"\s*[▣▪•]\s*", " / ", text)
    text = text.replace("불 가", "불가").replace("가 능", "가능")
    text = re.sub(r"(\d) 개월", r"\1개월", text)
    return text.replace("합하 여", "합하여").replace("보 호됩니다", "보호됩니다")


def _opening(value):
    """The full row is evidence. Closing-only channels never imply signup."""
    split = re.search(r"(?:[▣▪•,\-]\s*|\n\s*)해지\s*[:：]", value)
    opening, rest = (value[:split.start()], value[split.end():]) if split else (value, "")
    text = _clean(opening).removeprefix("- ")
    if not (text.startswith("신규") or "가입가능" in key(text)):
        return None
    # An unqualified note below the closing channel can apply to both.
    for note in re.split("(?=※)", rest)[1:]:
        if not any(s in note for s in ("해지", "입금", "출금")):
            text += " " + _clean(note)
    return re.sub(r"^신규\s*[:：]\s*", "", text)


def _early(value):
    # Keep the formula, minimum, all time bands and both caps. Discard only the
    # illustration and its disclaimer, which are not terms of the contract.
    text = _clean(value).removeprefix("및 산출근거 ").lstrip("▣ /")
    if "중도해지 이율 계산 예시" in text and "위 그림은" in text:
        text = re.sub(r"※ 위 그림은 [^※☞▣.]*?실제 적용되는 중도해지이율이 아닙니다\.", "", text)
        text = text.replace("(중도해지 이율 계산 예시)", "").strip()
        text = text.replace(" / 긴급 자금수요 등으로 중도해지할 경우 정기예금 중도해지이자율에 비해 회전식 정기예금이 유리할 수 있음", "")
        factors = re.findall(r"기본이율 x (\d+%) x 경과일수/계약일수", text)
        if len(factors) == 4 and "예치기간 이 율" in text:
            text = re.sub(r"기본이율 x (\d+%) x 경과일수/계약일수", r"\1", text)
            text = text.replace("예치기간 이 율", "기본이율 × 적용률 × 경과일수/계약일수. 예치기간별 적용률")
    text = text.replace("※ 적용율 가입기간 적용율", "가입기간별 적용률").replace("중도 해지이율", "중도해지이율")
    text = re.sub(r"신규가입일 당시 영업점 및 인터넷 홈페이지에 고시한 예치\s*기간\s*별 "
                  r"중도해지이율로 셈한 이자를 합계하여 지급", "신규 가입일의 예치기간별 중도해지이율 적용", text)
    text = re.sub(r"☞ 중도해지 이율은 가입일 당시 이 (적금|예금)의 기본이율을 초과 할 수 없습니다\.\s*"
                  r"☞ 중도해지\s*이자는 가입 당시 약정한 세전 이자금액을 초과할 수 없습니다\.",
                  "이율은 가입일 기본이율, 이자는 가입 당시 약정한 세전 이자금액을 넘을 수 없어요.", text)
    return " ".join(text.split())


def _incomplete(text):
    if not text or text.endswith(("단,", "다만,", "※", "~", "및", "(", "경우에는", "다음과 같이", "다만", "단, 다음")):
        return True
    if re.search(r"(?:^|\s)주\d*\)$", text):
        return True
    return text.count("(") > text.count(")") or text.count("[") > text.count("]")


def _availability(text):
    """Preserve the scope of O/X cells, conditions and exceptions."""
    sign = re.match(r"^([OXxㅇ])(?:\s+|$)", text)
    if sign:
        text = text[sign.end():]
        negative = sign[1] in {"X", "x"}
        if not text:
            return "불가" if negative else "가능"
        if negative and not text.startswith("불가"):
            return None
        if not negative and text.startswith("불가"):
            return None
    compact = key(text)
    positive = re.search(r"(?<!불)가능|할수있", compact)
    negative = re.search(r"불가|할수없|되지않", compact)
    if positive and negative and not any(x in compact for x in (
            "단,", "다만", "제외", "경우", "한해", "시에는", "당일에는", "최초입금", "한하여")):
        return None
    if not (positive or negative or re.match(r"\d+회(?:이내|까지|분할해지후)", compact)):
        return None
    if text.startswith("불가 이 ") and "불가합니다" in text:
        text = text[3:]
    return text


def _bonus(text):
    if len(text) <= 180 and re.search(r"\d\s*%", text):
        return text
    # Only a total explicitly labelled as such can be quoted without its table.
    # A subcategory ceiling or an exception can change the conclusion.
    flat = key(text)
    ceilings = re.findall(r"최고우대(?:금리|이율)(\d+(?:\.\d+)?%p?)", flat)
    if (len(ceilings) == 1 and flat.count("중도해지") == 1
            and "만기해지시제공되며,중도해지시에는제공하지않습니다" in flat
            and not any(s in flat for s in ("특별중도", "예외", "다만", "단,", "미만", "제외"))):
        return (f"조건 충족 시 최고 {ceilings[0]}로, 만기 해지 시 제공되며 중도해지 시에는 제공되지 않아요. "
                "세부 조건과 중복 적용 제한은 답변근거를 확인해 주세요.")
    return None


def _reference(evidence):
    return "세부 조건과 예외는 답변근거의 공시 원문에서 확인해 주세요.", evidence, False


def _rate_answer(rows, term):
    row = rows["기본금리"]
    text = _clean(row.value)
    if "가입기간" not in rows:
        if key(text) == "무이자":
            return "공시상 무이자예요.", [row], True
        # A single quoted demand-deposit rate has no contractual month.
        if term is None and re.fullmatch(r"연\s*\d+(?:\.\d+)?%(?:\s*\([가-힣, ]+\))?", text):
            return "공시 기준 " + text, [row], True
        return _reference([row])
    periods = available_periods(rows)
    if term is None:
        if len(periods) == 1:
            term = next(iter(periods))
        elif periods:
            return "확인할 가입기간이 필요해요.", [], False
        else:
            return _reference([row, rows["가입기간"]])
    if not (value := basic_rate(rows, term)):
        return None, [], False
    evidence = [row, rows["가입기간"]]
    if "특판" in rows:
        evidence.append(rows["특판"])
        value += " · 일반 조건 기준이며 특판 적용 여부는 답변근거에서 별도로 확인해 주세요."
    return value, evidence, True


def _deposit_limits(row):
    # Keep a complete deposit restriction, including its balance/interest
    # exception, separate from subsequent withdrawal or payment instructions.
    text = _clean(row.value)
    if row.topic == "입금제한":
        text = re.split(r"￭\s*출금제한|(?:②|/)\s*신용카드 결제", text)[0].strip()
        text = re.sub(r"^￭\s*입금제한\s*-\s*", "", text)
    return text


def _partial_with_context(topic, text, evidence):
    if topic == "가입금액" and len(evidence) > 1 and len(text) < 120:
        limits = " · ".join(_deposit_limits(r) for r in evidence[1:])
        if key(text) == "제한없음":
            if len(limits) <= 215:
                return "입금 제한 · " + limits, evidence, False
            return "입금에 별도 제한이 있어요. 답변근거에서 적용 범위와 예외를 확인해 주세요.", evidence, False
        return f"{text} · {evidence[-1].topic} 조건은 답변근거에서 함께 확인해 주세요.", evidence, False
    return _reference(evidence)


def _render(topic, rows, slots):
    value, evidence, verified = _value(topic, rows, slots)
    if topic not in ("가입제한", "가입대상", "가입방법", "해지방법", "비대면거래제한"):
        return value, evidence, verified
    if topic == "가입제한" and (audience := rows.get("가입대상")):
        if re.search(r"(?:[0-9]+|한|하나)(?:계좌|좌)", key(audience.value)):
            evidence.append(audience)
            value = _clean(audience.value)
            if topic in rows and "제한없음" not in key(rows[topic].value):
                value += " · " + _clean(rows[topic].value)
            if len(value) > 200 or _incomplete(value):
                value = "가입대상에 계좌 수 조건이 있어요. 답변근거를 확인해 주세요."
                verified = False
    restriction = rows.get("비대면거래제한")
    if restriction is None:
        return value, evidence, verified
    if restriction not in evidence:
        evidence.append(restriction)
    # Include the full applicability paragraph and all opening exceptions.
    # Keep the complete row as evidence, even when only the opening rule is requested.
    full = _clean(restriction.value)
    opening = re.split(r"■\s*비대면\s*해지\s*제한", full)[0].strip()
    note = full if topic in ("해지방법", "비대면거래제한") else opening
    if not note or _incomplete(note) or len(note) > 265:
        note = "비대면 거래에 별도 제한이 있어요. 대상과 예외는 답변근거를 확인해 주세요."
    if topic == "비대면거래제한" or not value or key(value) in {"제한없음", "가입좌수제한없음"}:
        return note, evidence, False
    return value + " · " + note, evidence, False


def _value(topic, rows, slots):
    row = rows.get(topic)
    if row is None:
        if topic == "해지방법" and "거래방법" in rows:
            trade = rows["거래방법"]
            if re.search(r"해지\s*[:：]", trade.value):
                return _render("거래방법", rows, slots)
        if topic == "가입금액" and ("입금한도" in rows or "입금제한" in rows):
            limits = [rows[t] for t in ("입금한도", "입금제한") if t in rows]
            condition = " · ".join(_deposit_limits(r) for r in limits)
            if len(condition) <= 220 and not _incomplete(condition):
                return "가입금액은 확인되지 않아요. 입금 조건 · " + condition, limits, False
            return "가입금액은 확인되지 않아요. 입금 조건은 답변근거를 확인해 주세요.", limits, False
        if topic == "기본금리" and "적용이율" in rows:
            return "기본금리만 따로 확인하기 어려워요. 적용이율은 답변근거에서 확인해 주세요.", [rows["적용이율"]], False
        return None, [], False
    term = slots.get("months")
    evidence = [row]
    text = _clean(row.value)
    if _incomplete(text):
        return None, [], False
    minimum = feature_minimum(rows)
    if topic in {"가입기간", "상품특징", "기본금리"} and minimum:
        if topic != "기본금리" or term is None or term < minimum:
            period, feature = rows["가입기간"], rows["상품특징"]
            message = (f"설명서의 가입기간 표에는 {_clean(period.value)}, 상품특징에는 "
                       f"{minimum}개월 이상으로 적혀 있어 최소 기간은 은행 확인이 필요해요.")
            if topic == "상품특징" and len(text) < 120:
                message = text + ". " + message
            if topic == "기본금리":
                message += " 이 기간의 기본금리는 확정하기 어려워요."
            return message, [period, feature], False
    if topic == "기본금리":
        return _rate_answer(rows, term)
    if topic == "우대금리":
        trade = rows.get("거래방법")
        if trade and re.search("우대(?:이율|금리)", key(trade.value)):
            evidence.append(trade)
            return "거래 채널에 따른 우대 조건도 있어요. 답변근거에서 적용 조건을 함께 확인해 주세요.", evidence, False
        bonus = _bonus(text)
        if not bonus:
            return _reference(evidence)
        if bonus != text:
            # A ceiling cannot answer a specific customer's individual benefit.
            return "개별 항목의 적용 여부와 우대 폭은 확정할 수 없어요. " + bonus, evidence, False
        text = bonus
    elif topic in {"만기후이율", "이자지급"}:
        text = text.removeprefix("및 산출근거 ").removeprefix("및 / ").lstrip("/ ")
    elif topic == "중도해지":
        text = _early(row.value)
        special = rows.get("특별중도해지")
        if special and key(special.value) not in {"해당사항없음", "불가", "없음"}:
            evidence.append(special)
            return ("일반 중도해지와 특별중도해지 조건이 따로 있어요. "
                    "적용 사유와 이율은 답변근거에서 함께 확인해 주세요."), evidence, False
    elif topic in {"재예치", "일부 인출", "부분인출", "자동만기해지", "만기앞당김", "휴일 만기"}:
        if row.label == "자동만기해지" and "휴일" in text:
            text = re.sub(r"^O\s+", "", text)
            if topic == "휴일 만기":
                text = "자동만기해지 시 · " + text
        elif topic != "휴일 만기":
            text = _availability(text)
            if not text:
                return None, [], False
        if topic == "일부 인출" and "부분인출" in rows:
            separate = rows["부분인출"]
            evidence.append(separate)
            return ("부분인출과 분할해지가 별도 항목이에요. "
                    "인출 가능한 금액과 제한은 답변근거에서 함께 확인해 주세요."), evidence, False
    elif topic == "수수료" and row.label != "수수료":
        text = row.label + " 조건 · " + text
    elif topic == "가입방법" and row.label == "거래방법":
        text = _opening(row.value)
    elif topic == "가입대상" and text == "제한없음":
        text = "제한 없음"
    elif topic == "가입금액" and row.label in {"가입(월불입)금액", "월불입액"} and not text.startswith("월"):
        text = "월 불입액 " + text
    elif topic == "입금제한":
        text = _deposit_limits(row)
    elif topic == "가입제한" and row.label == "가입좌수":
        text = "가입 좌수 " + text
    elif topic == "예금자보호":
        text = text.removeprefix("해 당 ").removeprefix("해당 ")
    elif topic == "적용이율" and (text.count("%") > 2 or re.search("구분|우대이율|우대금리", key(text))):
        return _reference(evidence)
    if _incomplete(text):
        return None, [], False
    # Never state an unrestricted amount or eligibility when an adjacent row
    # qualifies it. Include both complete rows or point to both in the PDF.
    related = {
        "가입대상": ("가입제한",), "가입금액": ("신규초입금", "입금한도", "입금제한", "목표금액"),
        "가입방법": ("가입가능시간",), "판매기간": ("판매한도",), "판매한도": ("판매기간",),
    }
    primary = text
    for name in related.get(topic, ()):
        other = rows.get(name)
        if other and not (other.label == "가입좌수" and key(other.value) == "제한없음"):
            evidence.append(other)
            if _incomplete(other.value):
                return None, [], False
            text += f" · {name} {_deposit_limits(other)}"
    if len(text) > (255 if topic == "중도해지" else 215):
        return _partial_with_context(topic, primary, evidence)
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
    needs_period = False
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
            if (len(names) == 1 and not verified and len(evidence) == 1
                    and value == _reference(evidence)[0] and evidence[0].topic == topic):
                if quote := focus.excerpt(evidence[0], question):
                    value = "“" + quote + "”\n개별 적용 여부는 답변근거의 전체 조건을 확인해 주세요."
            needs_period |= topic == "기본금리" and value == "확인할 가입기간이 필요해요."
            complete &= verified
            label = name if len(names) > 1 else (topic if topic in HEADINGS or topic == "납입 지연" else "기타 조건")
            lines.append(f"{label} · {value or '공시에서 확인하지 못했어요.'}")
            for clause in evidence:
                for span in clause.spans:
                    citations[(span.row.id, span.start, span.end)] = span.citation()
    if needs_period:
        lines.append("몇 개월 기준으로 기본금리를 확인할까요?")
    return dict(answer="\n".join(lines), status="OK" if complete else "INSUFFICIENT_EVIDENCE",
                citations=list(citations.values()), products=names)

"""A question belongs to a turn, not to the last cited disclosure.

Read typed inputs, reject uncertain changes, then advance by missing fields.
The search layer receives only the amounts selected for each contract.
"""
from dataclasses import dataclass, field
import re

from dialog_state import plain, normalized_units, update_term, TERM
from plan_amounts import extract, FOREIGN

# Ask types have distinct answer domains. Never interpret yes as an amount or
# as a choice between two products.
QUESTIONS = {
    "assets": "지금 따로 모아 둔 돈이 있으세요?",
    "method": "목돈을 맡길까요, 매달 모을까요? 두 가지를 함께 하셔도 돼요.",
    "held": "이미 모아 둔 돈은 얼마인가요? 실제 맡길 금액과 구분해서 볼게요.",
    "lump": "실제로 맡길 목돈은 얼마인가요?",
    "monthly": "매달 얼마씩 더 모으실 수 있으세요?",
    "term": "어느 정도 기간으로 볼까요? 개월이나 연 단위로 알려 주세요.",
    "currency": "어떤 통화인가요? 원화라면 ‘원’ 또는 ‘KRW’라고 알려 주세요.",
    "role": "이 금액은 보유금, 실제 맡길 목돈, 매달 넣을 돈, 목표 중 어느 것인가요?",
}
LABELS = {"held": "보유금", "lump": "예치할 목돈", "monthly": "매달", "savings_goal": "목표"}
# Vocabulary describes financial roles, not complete user sentences.
ROLES = {
    "held": ("보유", "가진돈", "가지고있", "수중", "모은돈", "모아둔", "모아놓", "모아뒀", "모았", "모아놨",
             "모아둠", "잔고", "모아온", "모여있", "현금", "saved", "ihave", "ivegot", "igot", "balance"),
    "monthly": ("매달", "매월", "다달이", "월납입", "월저축", "amonth", "한달에", "달마다", "정기납입", "monthly",
                "eachmonth", "permonth", "everymonth", "everypayday"),
    "lump": ("목돈", "맡기", "맡길", "맡겨", "예치", "거치", "묶어", "한꺼번에", "한번에", "넣어두", "deposit", "lumpsum", "park"),
    "savings_goal": ("목표", "목표액", "모으고싶", "모으려", "모을돈", "target", "goal"),
}
YES = {"ㅇ", "ㅇㅇ", "네", "예", "응", "웅", "넵", "있어", "있어요", "있음", "맞아", "맞아요", "yes", "yeah", "yep", "ido"}
NO = {"ㄴ", "ㄴㄴ", "아니", "아니요", "아뇨", "없어", "없어요", "없음", "no", "nope"}
REPAIR = ("답답", "헷갈", "모르겠", "이해가안", "못알아", "말했", "얘기했", "왜또", "다시묻", "또물어", "다니까", "frustrat", "alreadytold")
OTHER = ("부모님", "아버지", "어머니", "친구", "남편", "아내", "동생", "자녀", "다른사람", "동료",
         "언니", "누나", "오빠", "형이", "형은", "형제", "여동생", "누님", "엄마", "아빠", "지인",
         "friend", "father", "mother", "sister", "brother", "coworker", "colleague", "wife", "husband")
CONDITIONAL = ("가정", "라면", "이면", "있다면", "만약")
UNSAFE = ("안돼", "안되", "불가능", "못", "수없", "부담", "아닌", "않아", "아니야",
          "cant", "cannot", "dont", "would", "impossible", "unable", "unaffordable")
CONTRACT = ("가입", "이율", "금리", "이자", "우대", "수수료", "해지", "인출", "한도", "정기예금", "정기적금",
            "계좌", "공시", "설명서", "보호", "서류", "비과세", "특약", "자동이체", "실적", "월급", "연봉", "소득", "근거", "출처", "원문", "쪽수")


def has(text, terms):
    return any(t in text for t in terms)


def personal_clause(text):
    """Use an explicit new subject after reported speech, or ask again.
    Negative alternatives are removed only when a positive amount remains.
    """
    if has(plain(text), OTHER):
        parts = re.split(r"(?<!\S)(?=저는|제가|나는|내가|I\b)", text)
        if len(parts) == 2 and has(plain(parts[0]), OTHER):
            text = parts[1]
    if has(plain(text), OTHER):
        return text
    alternatives = re.split(r"\s*(?:말고|아니라|대신)\s*", text)
    if len(alternatives) == 2 and all(re.search(r"\d", part) for part in alternatives):
        text = alternatives[1]
    choice = re.fullmatch(r"(.+\d.+),\s*not\s+(.+\d.*)", text, re.I)
    if choice and not re.search(r"\b(?:and|or)\b", choice[2], re.I):
        text = choice[1]
    return text


def role(text):
    # The closest explicit label to the left binds to the next number.
    found = [(text.rfind(word), label) for label, words in ROLES.items() for word in words if word in text]
    if text.endswith("월") and not text.endswith("개월"):
        return "monthly"
    return max(found)[1] if found else None


@dataclass
class Change:
    amounts: dict = field(default_factory=dict)
    mode: str | None = None
    ask: str | None = None
    unresolved: dict | None = None


def decode(text, expected, amounts):
    """Bind each extracted span locally. Do not commit a partially resolved list."""
    change = Change()
    q = plain(text)
    regular = has(q, ROLES["monthly"] + ("적금", "조금씩", "모으기", "새로모", "추가저축", "저축도"))
    deposit = has(q, ROLES["lump"] + ("예금",))
    if (regular and deposit) or has(q, ("둘다", "두가지다", "병행", "both")):
        change.mode = "병행"
    elif regular:
        change.mode = "적금"
    elif deposit:
        change.mode = "예금"
    # Bind modifiers on either side of an amount, without borrowing the
    # next predicate ("... 맡기고 매달 ...", "... and save ... monthly").
    start = 0
    for i, m in enumerate(amounts):
        end = len(text)
        if i + 1 < len(amounts):
            gap = text[m.end:amounts[i+1].start]
            boundary = re.search(r"고|과|와|이랑|랑|[,;]|\band\b", gap, re.I)
            end = m.end + (boundary.start() if boundary else 0)
        label = role(plain(text[start:m.start])) or role(plain(text[m.end:end]))
        start = end
        if label is None and expected in LABELS:
            label = expected
        if not m.currency_known or label is None or label in change.amounts:
            if len(amounts) > 1:
                return Change(ask="role")
            return Change(ask="role" if m.currency_known else "currency",
                          unresolved=dict(value=m.value, label=label))
        change.amounts[label] = m.value
    if "monthly" in change.amounts and "lump" in change.amounts:
        change.mode = "병행"
    return change


def prompt(state, step, lead=""):
    import intake
    prior = state.get("pending")
    count = state.get("retry", 0) + 1 if prior == "plan." + step else 0
    state.set("retry", count, "server")
    state.set("pending", "plan." + step, "server")
    known = intake.summary(state)
    if known and not lead:
        lead = f"지금까지 말씀하신 조건은 {known}이에요."
    if step == "lump" and state.get("held"):
        lead = f"보유금 {state.get('held'):,}원 중 일부만 맡기셔도 돼요."
    if state.get("kind") == "병행" and step in ("lump", "monthly", "term"):
        lead = ("목돈 예치와 매달 저축을 함께 볼게요. " + lead).strip()
    if count:
        if count % 2:
            lead = ("말씀하신 내용부터 확인할게요. " + known + "." if known else "질문을 바꿔 볼게요.")
        else:
            lead = ("제가 놓친 부분이 있네요. " + known + "." if known else "한 번에 하나씩 볼게요.")
    follow = QUESTIONS[step]
    if count % 2:
        follow = {
            "lump": "보유금 전부를 맡길 계획이면 ‘전액’, 일부라면 그 금액을 알려 주세요.",
            "monthly": "한 달에 넣을 수 있는 금액을 ‘월 20만원’처럼 적어 주세요.",
            "term": "예를 들어 반년과 1년 중 어느 쪽이 가까우세요?",
            "method": "‘목돈’, ‘매달’, ‘둘 다’ 중에 골라 주세요.",
            "assets": "목돈이 없다면 ‘없어요’라고 하셔도 돼요.",
            "held": "현재 가지고 있는 금액을 말씀해 주세요. 예치금으로 확정하지 않아요.",
        }.get(step, follow)
    return "CLARIFY", (lead + " " + follow).strip()


def advance(state, question):
    """Return None to hand a product or non-planning turn back to the normal router."""
    original = question
    question = personal_clause(question)
    q = plain(question)
    pending = state.get("pending") or ""
    step = pending[5:] if pending.startswith("plan.") else None
    choose = has(q, ("추천", "골라", "맞는걸", "helpmechoose", "helpmepick", "recommend"))
    confused = has(q, REPAIR)
    held = has(q, ROLES["held"])
    mixed = has(q, ROLES["lump"]) and has(q, ROLES["monthly"] + ("모으기", "새로모", "저축도"))
    if has(plain(original), CONTRACT) or has(q, ("추천이유", "왜추천", "선정이유", "어떻게추천", "대출", "주식", "펀드", "청약", "채권", "부금", "증권", "주택", "저금통")):
        return None
    if has(q, ("상품보기", "목록", "종류", "어떤상품", "사용법", "다시설명", "고마", "감사", "그만", "처음부터")):
        return None
    # Limit ownership of ambiguous follow-ups to planning, never to product comparisons.
    menu = state.get("intent") == "목록"
    general = not has(q, ("적금", "예금", "통장", "상품명", "계좌", "비교"))
    money = any(c.isdigit() for c in q)
    complex_units = money and (re.search(r"\d\s*(?:[천백십]?조|[천백십억]\s*\d)", question) or has(q, ("million", "billion", "krw", "trillion")))
    # A conditional term on a selected contract asks the disclosure router
    # to evaluate that scenario. It must not start a second intake.
    conditional = has(q, CONDITIONAL) or re.search(r"\b(?:if|unless)\b", question, re.I)
    excluded = has(q, OTHER + UNSAFE) or re.search(r"\b(?:not|without)\b", question, re.I)
    unsafe = conditional or excluded
    guarded = money and (unsafe or FOREIGN.search(question))
    if confused and pending in ("monthly_budget", "lump_budget", "term") and not money:
        return prompt(state, pending.removesuffix("_budget"))
    if pending == "term" and re.search(r"\b(?:months?|years?)\b", question, re.I):
        step = "term"
    if pending == "saving_method" and q in YES | NO:
        step = "assets" if state.get("last_prompt", "").endswith("있으세요?") else "method"
    # An immediate correction may re-label a stated goal. Do not move
    # an older target when discussing an independent balance later.
    target = state.facts.get("savings_goal")
    if (target and not money and held and not unsafe and
            (pending == "goal_type" or step == "method" and target.turn == state.turn - 1 and not state.get("held"))):
        state.set("held", state.get("savings_goal"))
        state.set("savings_goal", None)
        return prompt(state, "method")
    product = not menu and (state.get("active") or state.get("intent") == "비교")
    if product and not step:
        personal = held and "잔고" not in q or mixed or guarded and (
            has(q, ROLES["monthly"] + ROLES["lump"]) or re.search(r"월\d", q))
        if not personal or (not excluded and (conditional or "?" in question)):
            return None
    explicit_amount = money and (role(q) or re.search(r"월\d", q))
    if not (step or mixed or general and (held or complex_units or guarded and (explicit_amount or not state.last) or
            (not money and (choose or menu and confused)))):
        return None
    if not general and not (step and q.rstrip("요") in ("적금", "예금", "예금과적금", "예금이랑적금", "예금이랑적금둘다")):
        return None
    if (money or step == "role") and unsafe:
        import intake
        known = intake.summary(state)
        reason = ("다른 분의 금액은 제외했어요." if has(q, OTHER) else
                  "가정한 금액은 반영하지 않았어요." if conditional else
                  "그 금액으로 납입 계획을 바꾸지 않았어요.")
        if known:
            reason += f" 지금 조건은 {known}이에요."
        # Resume the missing field. An excluded figure is not a reason to
        # ask for an already confirmed payment again.
        missing = step or {"term": "term", "monthly_budget": "monthly", "lump_budget": "lump"}.get(pending)
        if missing:
            return prompt(state, missing, reason)
        return "DIRECT", reason
    if step == "lump" and q in ("전액", "전부", "다", "모두", "all", "allofit") and state.get("held"):
        change = Change(amounts={"lump": state.get("held")})
    elif step == "currency" and q in ("원", "원화", "원화야", "원화요", "원화입니다", "krw", "won"):
        item = state.get("plan_unresolved")
        if not item:
            return prompt(state, "role")
        if not item["label"]:
            return prompt(state, "role")
        change = Change(amounts={item["label"]: item["value"]})
    elif step == "role" and not money and state.get("plan_unresolved") and role(q):
        change = Change(amounts={role(q): state.get("plan_unresolved")["value"]})
    elif FOREIGN.search(question):
        state.set("plan_unresolved", None)
        if step in ("role", "currency"):
            state.set("pending", None)
        return "CLARIFY", "외화 금액은 원화로 환산하지 않았어요. 원화로 계획 중인 금액을 알려 주시겠어요?"
    elif q in YES | NO:
        if step == "assets":
            if q in YES:
                return prompt(state, "held")
            return prompt(state, "monthly", "그럼 앞으로 조금씩 모으는 쪽을 살펴볼까요?")
        if step:
            return prompt(state, step)
        return None
    else:
        text = re.sub(r"\bone\s+(?=month|year)", "1 ", question, flags=re.I)
        text = re.sub(r"(\d+)\s*months?\b", r"\1개월", text, flags=re.I)
        text = re.sub(r"(\d+)\s*years?\b", r"\1년", text, flags=re.I)
        try:
            amounts = extract(text)
        except ValueError:
            return "CLARIFY", "금액 단위를 정확히 읽지 못해 조건을 바꾸지 않았어요. 원 단위로 다시 적어 주세요."
        duration = normalized_units(text)
        if not step and not amounts and not mixed:
            if confused and not state.get("held"):
                return prompt(state, "assets", "상품은 제가 좁혀 볼게요.")
            if choose:
                return prompt(state, "method")
            return None
        change = decode(text, "held" if step == "assets" else step, amounts)
        if step == "lump" and state.get("held") and state.get("held") == change.amounts.get("lump") and not role(q):
            # A repeated balance isn't consent to deposit the whole balance.
            return prompt(state, "lump")
        if change.ask:
            state.set("plan_unresolved", change.unresolved, "server")
            return prompt(state, change.ask)
        if not amounts and money and not TERM.search(duration):
            return "CLARIFY", "숫자만으로는 단위를 정하기 어려워요. 금액은 원 단위로, 기간은 개월로 알려 주세요."
        if not amounts and not change.mode and not TERM.search(duration):
            if confused or step:
                return prompt(state, step or "method")
            return None
        update_term(state, duration)
    state.set("plan_unresolved", None)
    for label, value in change.amounts.items():
        state.set(label, value)
    if change.mode and (state.get("kind") != "병행" or has(q, ("말고", "만할", "대신"))):
        state.set("kind", change.mode)
    if not state.get("kind"):
        if "lump" in change.amounts:
            state.set("kind", "예금")
        elif "monthly" in change.amounts:
            state.set("kind", "적금")
    mode = state.get("kind")
    if not mode:
        return prompt(state, "method")
    if mode in ("병행", "예금") and not state.get("lump"):
        return prompt(state, "lump")
    if mode in ("병행", "적금") and not state.get("monthly"):
        return prompt(state, "monthly")
    if not state.get("months") or state.get("ambiguous_term"):
        return prompt(state, "term")
    state.set("pending", None)
    state.set("retry", None)
    return "SEARCH_PLAN", ""

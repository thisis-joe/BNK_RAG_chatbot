"""Obtain just the missing part of a savings plan, and explain the current selection."""
import re

from decimal import Decimal

from dialog_state import AMOUNT, SCALE, AMOUNT_ROLES, normalized_units, plain, update_conditions


def summary(state):
    parts = []
    if state.get("purpose") and state.get("purpose") != "나중에 쓸 돈":
        parts.append(state.get("purpose"))
    if state.get("age"):
        parts.append(state.get("age"))
    for label in dict.fromkeys(AMOUNT_ROLES.values()):
        if state.get(label) is not None:
            parts.append(f"{label} {state.get(label):,}원")
    if state.get("held"):
        parts.append(f"보유금 {state.get('held'):,}원")
    if state.get("savings_goal") and (state.get("kind") != "예금" or state.get("held")):
        parts.append(f"목표 {state.get('savings_goal'):,}원")
    if state.get("monthly") and state.get("kind") != "예금":
        parts.append(f"매달 {state.get('monthly'):,}원")
    if state.get("lump") and state.get("kind") != "적금":
        parts.append(f"목돈 {state.get('lump'):,}원")
    if state.get("months"):
        parts.append(f"{state.get('months')}개월")
    return ", ".join(parts)


def projection(state):
    """Recompute on demand. A displayed past total is never a source of facts."""
    goal, monthly, months = (state.get(key) for key in ("savings_goal", "monthly", "months"))
    if state.get("kind") != "적금" or not (goal and monthly and months) or state.get("uncertain"):
        return None
    total = monthly * months
    base = f"매달 {monthly:,}원씩 {months}개월이면 이자를 제외한 원금은 {total:,}원이에요. "
    return base + (f"목표까지 {goal-total:,}원이 더 필요해요." if total < goal else "원금만으로 목표 금액에 도달해요.")


def required_payment(state):
    """Illustrate monthly principal. A calculated payment is never a customer fact."""
    goal, months = state.get("savings_goal"), state.get("months")
    if state.get("kind") == "적금" and goal and months and not state.get("ambiguous_term"):
        amount = (goal + months - 1) // months
        return f"이자를 빼고 {months}개월 동안 {goal:,}원을 모으려면 매달 {amount:,}원씩 넣으면 돼요."


def goal_step(state):
    """Only ask for a missing field of the current savings plan."""
    goal = state.get("savings_goal")
    if state.get("uncertain"):
        state.set("pending", "amount_unit", "server")
        return "CLARIFY", f"목표는 {goal:,}원으로 기억할게요. 매달 넣을 금액을 원 단위로 알려 주세요."
    if not state.get("monthly"):
        state.set("pending", "monthly_budget", "server")
        lead = required_payment(state) or f"목표는 {goal:,}원이에요."
        return "CLARIFY", lead + " 매달 얼마까지 모을 수 있으세요?"
    if not state.get("months"):
        state.set("pending", "term", "server")
        return "CLARIFY", f"말씀하신 조건은 {summary(state)}이에요. 몇 개월 동안 모으실 건가요?"
    if state.get("pending") in ("goal_type", "term", "monthly_budget", "lump_budget"):
        state.set("pending", None)
    return "DIRECT", f"목표는 {goal:,}원이에요. " + projection(state)


def clarify_revision(state, question):
    """Resolve a correction mentioning only an amount when two roles are plausible."""
    text = plain(question)
    pending = state.get("revision")
    if pending:
        state.set("revision", None)
        if text in ("취소", "아니", "그대로", "그대로둘게", "바꾸지마"):
            return "DIRECT", "기존 금액을 그대로 둘게요."
        role = re.sub(r"(?:이요|요|이에요|예요|말이야|으로)$", "", text)
        for label, field in pending["options"].items():
            if role in (plain(label), "매달" if field == "monthly" else plain(label)):
                state.set(field, pending["value"])
                return "DIRECT", f"{label} 금액을 {pending['value']:,}원으로 바꿨어요. 지금 조건은 {summary(state)}이에요."
    if not any(word in text for word in ("아니", "정정", "바꿔", "수정", "고쳐", "잘못")):
        return None
    options = {}
    if state.get("monthly") and state.get("kind") != "예금":
        options["월 납입액"] = "monthly"
    if state.get("lump") and state.get("kind") != "적금":
        options["목돈"] = "lump"
    for label in dict.fromkeys(AMOUNT_ROLES.values()):
        if state.get(label) is not None:
            options[label] = label
    if len(options) < 2:
        return None
    normalized = normalized_units(question)
    amounts = list(AMOUNT.finditer(normalized))
    if len(amounts) != 1:
        return None
    rest = plain(AMOUNT.sub("", normalized))
    # Any other content can name a role or change the task.
    tokens = ("잘못말했어요", "정정할게요", "아니요", "아니", "수정", "정정", "바꿔", "고쳐",
              "할게요", "해주세요", "해줘", "줘", "으로", "로", "요", "이에요", "예요")
    for token in tokens:
        rest = rest.replace(token, "")
    if rest:
        return None
    m = amounts[0]
    amount = Decimal(m[1]) * SCALE[m[2]]
    if amount != int(amount):
        return None
    state.set("revision", dict(options=options, value=int(amount)))
    return "CLARIFY", f"{', '.join(options)} 중 어떤 금액을 {int(amount):,}원으로 바꿀까요?"


def recall_plan(state, text):
    if any(word in text for word in ("잊어", "초기화", "지워", "새상담", "새로시작", "리셋", "비워")):
        return None
    if any(ch.isdigit() for ch in text) or any(word in text for word in ("비교", "추천", "가능한", "가입", "맞는", "금리", "한도", "적합", "어떤상품")):
        return None
    if (any(word in text for word in ("몇살", "몇세", "나이", "연령"))
            and any(word in text for word in ("몇살", "몇세", "말한", "기억", "라고했", "라했", "아시", "알아"))
            and any(word in text for word in ("내가", "내나이", "제나이", "말한", "기억", "라고했", "라했"))
            and not any(word in text for word in ("부터", "까지", "제한", "대상", "우대", "기준", "개설", "자격"))):
        age = state.get("age")
        return "DIRECT", f"앞서 {age}라고 말씀하셨어요." if age else "이 상담에서 아직 나이를 말씀하지 않으셨어요."
    if any(word in text for word in ("내조건", "얼마로바꿨", "얼마라했", "말한조건", "내가말한금액", "얼마라고했",
                                     "몇달로잡", "조건기억", "내가뭐라고했", "내가말한기간", "내가말한예산")):
        values = summary(state)
        return "DIRECT", f"지금 기억한 조건은 {values}이에요." if values else "이 상담에서 아직 확인한 금액이나 기간은 없어요."
    if (any(word in text for word in ("매달", "매월", "한달에", "월납입"))
            and any(word in text for word in ("얼마", "필요", "목표"))
            and not any(word in text for word in ("실적", "카드", "우대", "급여", "월급", "이자", "인출", "예금", "적금", "통장"))):
        if payment := required_payment(state):
            return "DIRECT", payment
    if any(word in text for word in ("얼마부족", "얼마모자", "얼마남았")) and state.get("savings_goal"):
        estimate = projection(state)
        if estimate:
            return "DIRECT", estimate
        if state.get("kind") != "예금":
            return "CLARIFY", "목표까지 남은 금액을 계산하려면 매달 모을 금액과 기간이 필요해요."
    return None


def next_step(state, question):
    text = plain(question)
    def mentions(*terms):
        return any(k in text for k in terms)

    if mentions("잊어", "초기화", "지워", "새상담", "새로시작", "리셋", "비워"):
        return None
    if mentions("지어내", "꾸며내", "금리만들", "네가정해", "최고로받는", "수익보장", "수익이제일"):
        return "INSUFFICIENT_EVIDENCE", "공시에서 확인한 조건만 안내할 수 있어요. 상품과 기간을 알려 주시면 기본금리와 우대 조건을 구분해 볼게요."
    if mentions("잔액조회", "계좌조회", "잔고조회", "비밀번호변경"):
        return "DIRECT", "여기서는 개인 계좌를 조회하거나 변경할 수 없어요. 은행 앱이나 영업점을 이용해 주세요."
    if mentions("주식", "대출", "펀드", "코인") and not mentions("담보", "예금", "적금", "통장", "가입", "우대"):
        return "DIRECT", "여기서는 예금과 적금의 조건을 비교할 수 있어요. 다른 금융상품은 해당 은행에 문의해 주세요."
    if not (state.last and state.last.get("citations")) and mentions("몇페이지", "몇쪽", "원문위치", "무슨근거"):
        return "DIRECT", "아직 이 상담에 인용한 문서가 없어요. 상품 조건을 물어보시면 아래 ‘답변근거’에서 원문을 열 수 있어요."
    if state.last and state.last.get("citations"):
        if mentions("몇쪽", "몇페이지", "원문위치", "설명서어디", "왜믿", "출처가", "무슨근거", "근거보여", "근거좀", "다른은행설명서"):
            return "RECALL", "source"
        if mentions("선정이유", "추천이유", "선정기준", "고른이유", "골랐", "선택한이유", "다른후보", "추천한이유", "왜추천"):
            return "RECALL", "reason"
    if mentions("창을닫", "창닫", "종료하면", "대화를닫"):
        return "DIRECT", "이 창에서 상담하는 동안에만 조건을 이어서 써요. 새 상담을 시작하거나 은행을 바꾸면 조건이 초기화돼요."
    if mentions("투자", "이율", "가입", "금리", "이자", "개설", "만기", "정기", "서류", "우대", "해지", "인출", "수수료", "비교", "한도"):
        return None
    if mentions("꺼낼", "마음대로빼", "언제든빼", "수시로찾", "입출금이자유") and not state.get("active"):
        return "BROWSE", "liquid"
    if mentions("매번달라", "불규칙", "남는돈이달", "일정하지", "들쭉날쭉", "자유롭게넣", "못넣는달"):
        if not state.get("active") or state.get("menu") == "flexible":
            return "BROWSE", "flexible"
    if state.get("active") and state.get("pending") not in ("monthly_budget", "lump_budget", "term") and not mentions("추천", "다시찾", "새로찾", "골라", "다른상품"):
        return None
    if re.fullmatch(r"(?:외화|달러|유로)(?:예금|적금|상품)(?:도|이|은|는)?(?:있어|있나요|종류|뭐가있어|보여줘)요?", text):
        return "BROWSE", "foreign_" + ("적금" if "적금" in text else "예금" if "예금" in text else "상품")
    if mentions("매달", "매월", "한달에", "조금씩", "다달이", "원씩"):
        mode = "적금"
    elif mentions("목돈", "한꺼번에", "맡기고", "여윳돈", "보증금", "예치하고", "뒤에써야"):
        mode = "예금"
    else:
        mode = None
    pending = state.get("pending")
    if pending in ("goal_type", "amount_unit") and state.get("active"):
        return None
    if (not state.last and not mode and not pending and
            mentions("저축은처음", "돈을모", "돈을좀모", "저축하고", "돈좀모", "저축을시작")):
        state.set("pending", "saving_method", "server")
        return "CLARIFY", "상품 이름은 몰라도 돼요. 지금 있는 돈을 맡기려는 건가요, 아니면 앞으로 조금씩 모으려는 건가요?"
    if state.get("intent") == "탐색" and not mode:
        return None
    if not mode and pending not in ("monthly_budget", "lump_budget", "term", "amount_unit"):
        return None
    if not mode and not re.search(r"\d", normalized_units(question)):
        return None
    if mode and not re.search(r"\d", text) and mentions("힘들", "어렵", "걱정", "방법", "뭐야", "차이"):
        return None
    if mode:
        state.set("kind", mode)
    mode = state.get("kind")
    if mode is None:
        return None
    if update_conditions(state, question):
        return None
    amount = state.get("monthly" if mode == "적금" else "lump")
    if not amount:
        if mode == "적금" and state.get("savings_goal"):
            return goal_step(state)
        state.set("pending", "monthly_budget" if mode == "적금" else "lump_budget", "server")
        return "CLARIFY", "매달 얼마 정도를 모으고 싶으세요?" if mode == "적금" else "지금 맡길 수 있는 목돈은 얼마인가요?"
    if not state.get("months") and not state.get("ambiguous_term") and not mentions("추천", "찾아", "골라"):
        state.set("pending", "term", "server")
        return "CLARIFY", f"{summary(state)}으로 생각하고 계시군요. 기간은 몇 개월로 볼까요?"
    state.set("pending", "term", "server")
    return None


def recall(state, kind):
    citations = state.last["citations"]
    if kind == "duplicates":
        files = {c.get("sourceUrl") or c["productName"] for c in citations}
        clauses = {(c["documentId"], c["snippet"]) for c in citations}
        answer = f"직전 답변은 설명서 {len(files)}개에서 {len(clauses)}개 구절을 인용했어요. "
        if len(clauses) > len(files):
            answer += "같은 설명서에서 여러 조건을 각각 인용해서 제목이 반복된 거예요. "
        answer += "아래 ‘답변근거’에서 설명서별로 원문을 확인할 수 있어요."
    elif kind == "source":
        labels = []
        for c in citations:
            page = re.search(r" p(\d+)-\d+$", c["title"])
            kind = next((w for w in ("특약", "약관") if w in c["title"]), "설명서")
            location = c["productName"] + " " + kind + (f" {page[1]}쪽" if page else "")
            if location not in labels:
                labels.append(location)
        answer = state.bank + "의 " + ", ".join(labels) + "에서 확인했어요. 아래 ‘답변근거’를 펼치면 인용문과 PDF가 있어요."
    elif state.get("intent") == "탐색":
        answer = f"말씀하신 {summary(state)} 조건으로 가입 대상과 금액, 기간을 공시에서 대조했어요. "
        answer += "비교할 수 있는 후보를 최대 두 개만 보여드려요. 금리가 가장 높은 순서나 가입 승인 결과는 아니에요."
    elif state.get("intent") == "목록":
        answer = "방식과 특징을 살펴보기 위한 공시 예시예요. 금액과 기간을 말씀하시면 그 조건으로 다시 찾아볼게요."
    else:
        answer = "앞서 선택하신 상품의 공시에서 해당 조건을 확인했어요. 답변근거에서 원문을 볼 수 있어요."
    return dict(answer=answer, citations=citations, status="OK")

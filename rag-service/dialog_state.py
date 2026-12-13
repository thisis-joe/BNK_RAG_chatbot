"""Single-worker, bounded session memory. No history is restored from query logs."""
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
import re
from threading import Lock
from time import monotonic


@dataclass(frozen=True)
class Fact:
    value: object
    turn: int
    origin: str


@dataclass
class Consultation:
    bank: str
    turn: int = 0
    facts: dict[str, Fact] = field(default_factory=dict)
    last: dict | None = None

    def get(self, name, default=None):
        return self.facts[name].value if name in self.facts else default

    def set(self, name, value, origin="user"):
        if value is None:
            self.facts.pop(name, None)
        else:
            self.facts[name] = Fact(value, self.turn, origin)

    def reset(self):
        self.facts.clear()
        self.last = None
        self.turn = 0

    def clear_product(self):
        """An unresolved contract makes references unsafe, not the customer's own plan."""
        for key in ("active", "candidates", "recent_pair", "topics", "evidence", "seen", "preference", "menu",
                    "intent", "pending", "unitless", "uncertain", "delay_months"):
            self.facts.pop(key, None)
        self.last = None

    def conditions(self):
        return {key: f.value for key, f in self.facts.items()
                if key in ("age", "monthly", "lump", "months", "kind")}


class Sessions:
    """Serialize only overlapping turns for a key. Switching banks discards both directions."""
    def __init__(self, capacity=512, ttl=1800):
        self.items = OrderedDict()
        self.locks = [Lock() for _ in range(64)]
        self.guard = Lock()
        self.ttl = ttl
        self.capacity = capacity

    @contextmanager
    def open(self, key, bank):
        if not key:
            yield Consultation(bank)
            return
        with self.locks[hash(key) % len(self.locks)]:
            with self.guard:
                now = monotonic()
                while self.items and now - next(iter(self.items.values()))[0] > self.ttl:
                    self.items.popitem(last=False)
                _, state = self.items.pop(key, (now, None))
            if state is None or state.bank != bank:
                state = Consultation(bank)
            yield state
            with self.guard:
                if state.turn:
                    self.items[key] = (monotonic(), state)
                while len(self.items) > self.capacity:
                    self.items.popitem(last=False)


sessions = Sessions()


def plain(text):
    return re.sub(r"[^0-9a-z가-힣ㄱ-ㅎ]", "", text.lower())


def direct(state, question):
    """Social utterances can only return a fixed, non-financial response."""
    q = plain(question)
    if re.fullmatch(r"(?:됐어|그만|이제|우리)?(?:다시시작|처음부터|새로시작|새상담|새채팅|(?:대화|상담|기록)?초기화)(?:해줘|하자|해주세요|할래|요|시작|다시)?", q):
        state.reset()
        return "RESET", f"이전 상담 내용을 지웠어요. {state.bank}에서 새 상담을 시작할게요."
    greeting = re.match(r"^(?:안녕(?:하세요|하십니까|하세용)?|반가워요?|하이|ㅎㅇ|hello|hi|좋은아침(?:이에요)?)", q)
    rest = q[greeting.end():] if greeting else q
    if greeting and rest in ("", "반가워요", "반갑습니다", "챗봇", "상담사님", "친구", "ㅎㅎ"):
        return "DIRECT", "안녕하세요! 어떤 점이 궁금하세요?"
    if re.fullmatch(r"(?:네|응|정말|너무|알겠어(?:요)?|덕분에)?(?:고마워|고맙습니다|감사(?:해|합니다)?|도움(?:이)?됐어|수고했어|잘가|안녕히계세요|다음에봐|바이|ㄱㅅ|땡큐|thanks)(?:요|요잘가|ㅎㅎ|용|요수고하세요)?", rest):
        return "DIRECT", "도움이 됐다니 기뻐요. 편안한 하루 보내세요!"
    if not any(term in rest for term in ("금리", "가입", "해지", "인출", "기간", "얼마", "통장", "비교해", "원씩", "예금", "적금", "이자", "우대")):
        if any(term in rest for term in ("어느은행", "어떤은행", "선택한은행", "여기은행", "무슨은행")):
            return "DIRECT", f"지금은 {state.bank} 상담이에요. ‘은행 변경’에서 다른 은행을 선택할 수 있어요."
        if any(term in rest for term in ("도움", "도와", "무엇을할", "뭘할", "뭐할", "물어", "쓰는법",
                                          "사용법", "이용방법", "사용방법", "사용해", "기능", "주요질문", "질문예시",
                                          "뭐하는", "넌누구", "너는누구", "누구세요", "어떤질문", "어떤상담", "은행변경", "은행바꾸", "출처", "근거보")):
            return "DIRECT", ("상품 이름이나 저축 목표를 말씀해 주세요. 예적금 조건을 설명하거나 두 상품을 비교해 드려요. "
                              "원문은 ‘답변근거’에서, 다른 은행은 ‘은행 변경’에서 확인하세요.")
        if any(term in rest for term in ("힘들", "힘드", "어렵", "막막", "걱정", "안모", "속상", "답답", "쉽지않")):
            return "DIRECT", "돈을 모으는 일이 쉽지 않죠. 매달 조금씩 모으실 건가요, 목돈을 맡기실 건가요?"
    return None


AMOUNT = re.compile(r"(?<![\d.])(\d{1,12}(?:\.\d+)?)\s*(억|천만|백만|만|천)?\s*원")
SCALE = {None: 1, "천": 1000, "만": 10000, "백만": 1000000, "천만": 10000000, "억": 100000000}


# Count words adjacent to explicit units only. Keep approximations and idioms textual.
_ONES = ("", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉")
_TENS = ("", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔")
_COUNTS = {ten + one: str(i * 10 + j) for i, ten in enumerate(_TENS) for j, one in enumerate(_ONES)
           if i or j}
_COUNTS["스무"] = "20"
_COUNT_WORD = re.compile(r"(?<![가-힣0-9])(" + "|".join(sorted(_COUNTS, key=len, reverse=True)) +
                         r")(?=\s*(?:살|세(?!금|전)|달(?!에\s*\d)|개월))")


def normalized_units(text):
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"(?<![가-힣])반년", "6개월", text)
    digits = "영일이삼사오육칠팔구"
    text = re.sub(r"(?<![가-힣])([일이삼사오육칠팔구])\s*년(?!생|도)", lambda m: str(digits.index(m[1])) + "년", text)
    text = re.sub(r"(\d+)년\s*반", r"\1년 6개월", text)
    text = re.sub(r"(?<![\d.])(\d+)\s*만\s*([1-9])\s*천\s*원",
                  lambda m: str(int(m[1]) * 10000 + int(m[2]) * 1000) + "원", text)
    return _COUNT_WORD.sub(lambda m: _COUNTS[m[1]], text)


# Evidence thresholds and the customer's actual budget have different uses.
AMOUNT_ROLES = {"평균잔액": "평균 잔액", "평잔": "평균 잔액", "카드실적": "카드 실적",
                "카드이용액": "카드 실적", "카드사용액": "카드 실적", "연봉": "연봉",
                "월급": "월급", "월소득": "월 소득", "연소득": "연 소득", "목표금액": "목표",
                "목표액": "목표", "목표": "목표"}
ROLE_PATTERN = re.compile("(" + "|".join(AMOUNT_ROLES) + r")(?:은|는|이|가|을|를|으로|로|이[고면]|으로는)?(?:월)?$")


def separate_amounts(state, text):
    """Exclude explicitly labelled amounts before inferring a savings plan."""
    end = 0
    result = []
    for m in AMOUNT.finditer(text):
        prefix = text[end:m.start()]
        role = ROLE_PATTERN.search(plain(prefix))
        result.append(prefix)
        label = AMOUNT_ROLES[role[1]] if role else None
        if not label and plain(text[m.end():]).startswith(("이목표", "을목표", "목표")):
            label = "목표"
        if label:
            amount = Decimal(m[1]) * SCALE[m[2]]
            if amount == int(amount):
                state.set("savings_goal" if label == "목표" else label, int(amount))
            result.append(" ")
        else:
            result.append(m[0])
        end = m.end()
    return "".join(result) + text[end:]


TERM = re.compile(r"(?<![\d.])(\d{1,3})\s*(?:년(?!생|도)(?:\s*(\d{1,2})\s*(?:개월|달))?|(개월|달))")


def update_term(state, text):
    terms = []
    last_end = 0
    for match in TERM.finditer(text):
        # A duration belongs to its local predicate. Missed instalments do
        # not change the customer's chosen contract or its rate period.
        before, after = plain(text[last_end:match.start()]), plain(text[match.end():])
        months = int(match[1]) if match[3] else int(match[1]) * 12 + int(match[2] or 0)
        if (before.endswith(("연체", "미납", "납입지연")) or
                after.removeprefix("동안").lstrip("을이나째").startswith(("밀렸", "밀리", "연체", "미납", "못냈", "못넣"))):
            state.set("delay_months", months)
            last_end = match.end()
            continue
        if re.search(r"말고|아니라|대신|정정|취소", text[last_end:match.start()]):
            terms.clear()
        last_end = match.end()
        terms.append(months)
    if terms:
        ambiguous = len(set(terms)) > 1
        if state.get("months") and state.get("months") != terms[0]:
            state.set("prior_months", state.get("months"))
        state.set("months", None if ambiguous else terms[0])
        state.set("ambiguous_term", True if ambiguous else None)


_AGE = re.compile(r"(?<!\d)(?:만\s*)?\d{1,3}\s*(?:세(?!전|금)|살|대(?!출))|미성년자?")
_RELATIVE = r"(?:자녀|아이|아들|딸|동생|부모님|어머니|아버지|배우자)"


def remember_age(state, text):
    """Keep quoted eligibility limits and a relative's age out of the customer's facts."""
    ages = list(_AGE.finditer(text))
    for match in reversed(ages):
        before, after = plain(text[:match.start()]), plain(text[match.end():])
        if after.startswith(("이상", "이하", "미만", "초과", "부터", "까지", "기준", "제한", "도", "라면", "이면")):
            continue
        if re.search(_RELATIVE + r"(?:의?나이)?(?:가|이|는|은|도)?(?:올해|지금|아직)?$", before) or re.match(_RELATIVE, after):
            continue
        state.set("age", match[0].strip().replace("살", "세"))
        return
    if not ages and (state.get("age") or state.get("intent") == "가입상담" or "가입대상" in state.get("topics", [])):
        exact = re.search(r"(?:^|\s)만\s*([가-힣]+?)(?:이에요|예요|입니다|이요|요)?[.!? ]*$", text)
        if exact and exact[1] in _COUNTS and not re.search(_RELATIVE, text):
            state.set("age", "만 " + _COUNTS[exact[1]] + "세")


def update_conditions(state, question):
    """Read explicit quantities only. Never take numbers from model text."""
    text = separate_amounts(state, normalized_units(question))
    text = re.sub(r"한\s*달에", "매달 ", text)
    if state.get("uncertain") and state.get("unitless") and re.fullmatch(r"(?:원|만원|천원)(?:단위)?(?:이야|야|예요|이에요|요|입니다)?", plain(text)):
        text = str(state.get("unitless")) + plain(text)
    remember_age(state, text)
    update_term(state, text)
    kind = None
    if re.search(r"매달|매월|한\s*달에|(?<!개)월\s*\d|적금|다달이|씩\s*모", text):
        kind = "적금"
    elif re.search(r"목돈|한꺼번에|일시금|한\s*번에|거치식", text):
        kind = "예금"
    if kind:
        state.set("kind", kind)
    matches = list(AMOUNT.finditer(text))
    if matches:
        for m in matches:
            prefix = text[:m.start()]
            modes = re.findall(r"매달|매월|(?<!개)월|목돈|일시금|한꺼번에", prefix)
            monthly = (modes[-1] in ("매달", "매월", "월") if modes else state.get("kind") == "적금")
            amount = Decimal(m[1]) * SCALE[m[2]]
            if amount == int(amount):
                state.set("monthly" if monthly else "lump", int(amount))
        state.set("unitless", None)
        state.set("uncertain", None)
    elif re.search(r"(?:매달|매월|다달이|(?<!개)월|목돈|아니)\s*\d+(?![\d.]|\s*(?:개월|달|년|세|살|대|%))", text) or re.fullmatch(r"\s*\d+\s*", text):
        bare = re.findall(r"\d+", text)
        state.set("unitless", int(bare[0]) if len(bare) == 1 else None)
        state.set("uncertain", True)
    return state.get("uncertain", False)

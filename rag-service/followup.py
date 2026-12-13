"""Resolve a turn against confirmed product names and the customer's own quantities."""
import re

from dialog_state import normalized_units, plain
from clause_index import HEADINGS


def mentioned(text, words):
    return any(word in text for word in words)


def reference(text, previous):
    """Return a single unambiguous reference. Partial names only match visible candidates."""
    if len(previous) < 2:
        return []
    for i, words in enumerate((("첫번째", "첫째", "전자인", "앞에거", "앞쪽", "첫상품", "처음말한", "처음적은", "처음물어본", "앞상품"),
                               ("두번째", "둘째", "후자인", "뒤에거", "뒤쪽", "두번째상품", "나중에말한", "뒤상품"))):
        if mentioned(text, words):
            return [previous[i]]
    hits = []
    for i, name in enumerate(previous):
        product = plain(name).removeprefix("bnk")
        others = [plain(n) for n in previous if n != name]
        # Require a distinguishing name fragment followed by a reference particle.
        for m in re.finditer(r"(?=(.{2,16}?)(?:쪽|의|만요|만다시|으로|은|는|에대해|부터|말고))", text):
            part = m[1]
            if part in product and all(part not in other for other in others) and part not in ("정기", "주거래", "기본"):
                hits.append((m.start(), i, part))
    if len({i for _, i, _ in hits}) == 1:
        _, i, part = min(hits)
        return [previous[1-i if part + "말고" in text else i]]
    return []


def contextual_topics(text, question, labels, state, comparison):
    """Interpret units, audience, channel and scope independently of the product spelling."""
    labels = list(labels)
    previous = state.get("topics", [])
    units = plain(normalized_units(question))
    def add(label):
        if label not in labels:
            labels.append(label)

    for heading in HEADINGS:
        if heading not in ("부분인출", "적용이율") and plain(heading) in text:
            add(heading)
    if not labels and len(previous) == 1 and mentioned(text, ("몇번", "횟수", "그날", "그때", "어떻게돼")):
        labels = previous.copy()
    delay = state.facts.get("delay_months")
    delayed = delay and delay.turn == state.turn
    if not labels and (delayed or mentioned(text, ("밀렸", "밀리", "미뤄", "연체", "미납"))
                       or "납입 지연" in previous and "만기" in text and mentioned(text, ("늦", "미뤄", "밀", "연장"))):
        add("납입 지연")
    interest = mentioned(text, ("금리", "이율", "이자", "우대", "세전", "연몇", "퍼센트"))
    if mentioned(text, ("기본이자", "기본연", "연이율", "기본으로", "기본은", "기본만", "기본얼마", "기본몇")) or (
            "기본" in text and (comparison or mentioned(text, ("우대", "가산", "금리", "이율")))):
        add("기본금리")
        interest = True
    if mentioned(text, ("우대", "가산금리", "추가이율")) or "가산" in text and "기본금리" in labels:
        add("우대금리")
        if "자동이체" in labels and not mentioned(text, ("등록방법", "이체방법", "이체일", "이체한도", "이체주기")):
            labels.remove("자동이체")
        if not mentioned(text, ("기본", "약정")) and "기본금리" in labels:
            labels.remove("기본금리")
    if mentioned(text, ("외국인", "비거주", "신청대상", "대상", "자격", "개인사업자", "법인", "직장인", "청소년",
                        "몇살", "몇세", "연령", "나이", "가입자", "개인도", "개인만", "미성년", "급여소득자", "개인자격", "누가")):
        add("가입대상")
    if re.search(r"\d{1,3}(?:세|살|대)(?:이상|이하|초과|미만|부터|까지|라면|이면|도)", units):
        add("가입대상")
    if mentioned(text, ("창구", "지점", "어디가", "어디로", "어디에", "어디서", "폰으로", "앱", "스마트폰",
                        "온라인", "대면", "여는곳", "만들곳", "개설방법", "가입경로")):
        add("가입방법")
    if mentioned(text, ("몇계좌", "가입좌수", "몇개까지", "하나더", "계좌수", "계좌까지", "여러통", "두통", "두계좌",
                        "추가개설", "더개설", "분산가입", "개설제한", "가입횟수", "추가가입", "복수가입")):
        add("가입제한")
    if mentioned(text, ("판매기간", "언제까지파", "언제까지팔", "언제까지판", "판매종료")):
        add("판매기간")
    if mentioned(text, ("특별해지", "특별중도", "특별히깨", "특별사유")):
        add("특별중도해지")
        labels = [t for t in labels if t not in ("중도해지", "기본금리")]
    if mentioned(text, ("자동이체", "자동납부", "자동으로빠", "자동으로빼")) and "우대금리" not in labels:
        add("자동이체")
    if mentioned(text, ("지원금", "매칭금", "장려금")):
        add("지원금")
    if mentioned(text, ("자유롭게", "정액식", "자유식", "자유적립", "정기적립", "적립방식", "일정하게")):
        add("적립방법")
    if "가입방법" in labels and mentioned(text, ("해지", "닫는", "닫을", "닫고")):
        if not mentioned(text, ("신규", "가입", "개설", "열고", "열때", "만들")):
            labels.remove("가입방법")
        add("해지방법")
    if "휴일 만기" in labels and not ("만기" in text or "끝" in text or "해지" in text or "만료" in text):
        labels.remove("휴일 만기")
    if "일부 인출" in labels and "나눠" in text and not mentioned(text, ("빼", "찾", "인출", "해지", "꺼내")):
        labels.remove("일부 인출")
    if mentioned(text, ("돈을넣", "돈넣", "매회", "입금액", "잔액한도", "최소얼마", "상한", "최소액", "최고액",
                        "월최고", "월최대", "최대얼마", "시작금", "최저금", "얼마를", "얼마예", "액수")) and not interest:
        add("가입금액")
    if not interest and not mentioned(text, ("지연", "늦게", "연체", "수수료", "보호", "세후", "송금", "보낼", "이체한도", "인출한도", "출금")):
        if re.search(r"\d+(?:천|백|만|억|천만|백만)?원", units) or (
                "원" in units and mentioned(units, ("만원", "천원", "억원"))):
            add("가입금액")
        if (not delayed and re.search(r"\d+(?:달|개월|년)", units)) or mentioned(units, ("얼마나오래", "얼마나길", "언제끝", "끝나는시점", "년짜리", "달짜리", "기간폭")):
            add("가입기간")
    if "이자" in text and mentioned(text, ("매월", "매달", "월마다", "월이자로", "언제", "지급", "받는날")):
        add("이자지급")
    elif not labels and "이자" in text and mentioned(text, ("붙", "얼마", "이율", "받", "생기")):
        if mentioned(text, ("한도", "초과", "가득")) and mentioned(previous, ("입금한도", "가입금액")):
            add("입금한도")
        elif not mentioned(text, ("입금", "이체", "넘", "굴리", "해지", "세후")):
            add("기본금리")
    if not labels and mentioned(text, ("정정", "바꿔", "아니", "수정", "다시", "그대로", "그조건", "그건", "그쪽")):
        labels = previous.copy()
    if "가입제한" in previous and mentioned(text, ("분기", "여러", "남은", "추가", "나눠", "계좌", "제한")):
        add("가입제한")
    if "가입제한" in labels and not mentioned(text, ("대상", "나이", "누구", "몇살")) and "가입대상" in labels:
        labels.remove("가입대상")
    if "입금한도" in labels and "가입금액" in labels:
        labels.remove("가입금액")
    if "자동만기해지" in labels and "중도해지" in labels:
        labels.remove("중도해지")
    if len(labels) > 1 and "상품특징" in labels:
        labels.remove("상품특징")
    return labels

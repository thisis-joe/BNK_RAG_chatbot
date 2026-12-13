"""Route service and social questions without opening the bank catalogue."""
import re

# Keep a narrow boundary. An ambiguous first message has no product to inherit.
FINANCIAL = ("적금", "예금", "통장", "계좌", "부금", "저금통", "저축", "금리", "이자", "이율", "납입",
             "인출", "만기", "우대", "가입", "개설", "해지", "재예치", "대출", "청약", "연금", "예치",
             "목돈", "매달", "매월", "다달이", "개월", "상품추천", "모으", "저금", "정기", "한도", "수수료",
             "bnk", "dream", "펀드", "주식", "기간", "얼마", "적립", "자동이체", "이체", "추천")
REQUEST = ("그거", "그건", "이거", "그걸", "이걸", "그상품", "아까", "방금", "앞에서", "직전", "두번째", "첫번째",
           "그돈", "그금액", "그액수", "이전에", "위에서", "그조건", "비교해", "비교좀", "일부만", "혼자",
           "금액", "빼도", "서류", "대상", "원씩", "얼만", "분할", "미성년", "들고싶")
STYLE = ("쉽게", "쉬운", "천천히", "짧게", "간단", "길면", "어려운", "풀어", "전문용어", "반말", "사투리", "오타")


def session_command(text):
    """Handle session controls before a pending form or a remembered fact can win."""
    def mentions(terms):
        return any(term in text for term in terms)

    scope = mentions(("상담", "대화", "채팅", "조건", "앞내용", "지금까지", "전부", "기록", "이전", "싹", "새손님", "기억"))
    change = mentions(("비우", "비워", "지워", "지우", "삭제", "잊어", "잊고", "잊지", "리셋", "초기화", "새로시작", "새로할", "처음부터시작", "다시시작"))
    asking = mentions(("언제", "어떻게", "어디", "방법", "버튼", "되나요", "되면", "지워지", "삭제되", "하나요",
                       "하는지", "하면", "할때", "한후", "초기화전", "지우기전", "지우면", "지워져", "잊으면", "초기화후"))
    negated = any(verb + ending in text for verb in ("지우", "잊", "비우", "하", "시키", "되")
                  for ending in ("지마", "지말", "지않"))
    if scope and change and (negated or mentions(("안지워", "안잊", "안해도", "초기화말고"))):
        return "DIRECT", "지금까지 말씀하신 조건을 유지할게요."
    if asking and scope and (change or (mentions(("상담", "대화", "채팅", "기록", "기억"))
                                       and mentions(("보관", "저장", "사라")))):
        return "DIRECT", "이 화면의 상담 내용은 이 탭에서만 이어져요. 탭을 닫거나 ‘상담 종료’를 누르면 다음 상담으로 이어지지 않아요."
    if scope and change and not mentions(("잊어버", "비밀번호", "자동이체삭제", "계좌삭제")):
        return "RESET", ""
    return None


def guidance(text, has_context):
    def mentions(terms):
        return any(term in text for term in terms)

    if mentions(("긴장", "민망", "불안", "걱정", "답답", "속상", "부담", "막막", "무서", "힘들")) and not mentions(
            ("가입", "해지", "얼마", "추천", "만기", "이율", "금리", "적금", "예금")):
        return "DIRECT", "편하게 말씀하셔도 돼요. 돈을 조금씩 모으고 싶으신가요, 목돈을 맡기고 싶으신가요?"
    if mentions(("근거", "원문", "출처", "pdf", "다운로드")) and mentions(("보려", "어디", "누르", "화면", "열어", "확인방법", "보는")):
        return "DIRECT", "답변 아래 ‘답변근거’를 펼치면 문서 이름과 쪽수, 원문을 볼 수 있어요. 거기서 PDF도 열 수 있어요."
    if mentions(("개인정보", "실명", "주민번호", "주민등록번호", "전화번호", "비밀번호", "계좌번호")) and mentions(
            ("적어", "쓰면", "써야", "입력", "알려", "말해", "보내", "필요", "써도")):
        return "DIRECT", "이름이나 계좌번호 같은 개인정보는 입력하지 마세요. 상품 이름과 궁금한 조건만으로 상담할 수 있어요."
    if mentions(("다른창", "새창", "다음번", "내일", "기억", "새상담", "닫으면", "대화내용", "지난상담")) and not mentions(FINANCIAL):
        return "DIRECT", "새 상담이나 은행 변경 후에는 이전 조건을 이어받지 않아요. 상품과 조건을 다시 말씀해 주세요."
    if (mentions(("입력", "표기", "적을때", "적어도", "써도", "쓰면", "쓰나요", "어떻게적"))
            and mentions(("숫자", "단위", "형식", "한글", "자릿수", "쉼표", "띄어쓰기"))
            and not mentions(("가입", "가능금액", "납입", "한도", "금리", "이율", "해지", "이체"))):
        return "DIRECT", "금액은 ‘20만원’처럼 숫자와 원 단위를 함께 적어 주세요. 기간은 ‘6개월’이나 ‘1년’처럼 적으면 돼요."
    if mentions(FINANCIAL) or re.search(r"\d+(?:만?원|달|년|세|대|살|천|만)", text):
        return None
    if mentions(("수고", "고맙", "감사", "고마", "그만할", "이만", "다음에봐", "다음에올", "마칠", "종료할", "덕분")) and not mentions(REQUEST):
        return "DIRECT", "도움이 필요하시면 언제든 다시 말씀해 주세요. 좋은 하루 보내세요!"
    if mentions(("잘못", "정정", "수정", "고쳐", "바꾸")) and mentions(("어떻게", "방법", "하려면")):
        return "DIRECT", "바꿀 항목과 새 값을 말씀해 주세요. 금액은 원 단위로, 기간은 개월이나 연 단위로 적어 주세요."
    if mentions(("처리", "업무", "상담원", "무엇", "뭐까지", "대신해")):
        return "DIRECT", "공시 내용을 설명하고 같은 은행의 두 상품을 비교해 드려요. 실제 가입이나 계좌 업무는 은행에서 진행해 주세요."
    if mentions(("비교", "차이", "두개", "두가지", "두상품")) and mentions(("어떻게", "질문", "쓰면", "적으", "말하", "이름")):
        return "DIRECT", "같은 은행의 두 상품 이름과 비교할 조건을 한 번에 적어 주세요. 같은 항목끼리 나란히 보여 드려요."
    if has_context or mentions(REQUEST) or re.search(r"\d", text):
        return None
    if mentions(STYLE):
        return "DIRECT", "편한 말로 천천히 적어 주세요. 어려운 용어는 풀어서 짧게 설명해 드릴게요."
    return "NAVIGATE", ""


# The answer may contain both a disclosed condition and a request for a live operation.
LIMITS = (
    (("세후", "실수령", "수령액확정", "이자확정", "이자보장", "실제로받", "실제받"), "개별 세금과 실제 수령액"),
    (("실시간", "지금판매", "지금팔", "판매중", "현재판매", "아직판매", "남은수량", "재고", "몇자리", "대기", "영업시간", "남은한도"),
     "실시간 판매·잔여 한도나 영업점 현황"),
    (("잔액조회", "계좌이체", "처리해줘", "해지해줘", "개설해줘", "가입시켜", "대신해줘", "예약해줘", "예약비용"),
     "개인 계좌 업무나 예약"),
    (("가입승인", "승인여부", "승인해", "합격여부", "선정여부", "당첨여부", "될지", "됐는지", "되었는지",
      "반영됐", "처리됐", "인정됐", "무조건", "대신해주", "보장해", "예측", "맞혀"), "개인별 승인·처리 결과나 향후 결과"),
)


def boundaries(text):
    return list(dict.fromkeys(reason for words, reason in LIMITS if any(w in text for w in words)))


def limit_answer(reasons, bank, result=None):
    note = "공시만으로는 " + ", ".join(reasons) + "에 대해 확답하기 어려워요. " + bank + "에 확인해 주세요."
    if not result or not result.get("citations"):
        return dict(answer=note, status="INSUFFICIENT_EVIDENCE", citations=[])
    return dict(result, answer=result["answer"] + "\n" + note,
                status="LLM_FALLBACK" if result["status"] == "LLM_FALLBACK" else "INSUFFICIENT_EVIDENCE")


def input_help(text):
    """Help people formulate a question without starting a product search."""
    if any(w in text for w in ("가입", "해지", "추천", "납입", "이자", "금리", "우대", "예금", "적금", "통장", "개월", "원씩")):
        return None
    if any(w in text for w in ("받아쓰기", "음성", "말로입력", "구두점", "문장부호", "오타")) and any(
            w in text for w in ("입력", "무시", "틀려", "잘못", "붙", "빼고", "읽어", "알아들", "알아볼", "고쳐")):
        return "DIRECT", ("편하게 말씀해 주세요. 상품명과 금액은 입력된 글자를 기준으로 읽어요. "
                          "다르게 적혔다면 ‘금액은 매달 20만원으로 수정해 줘’처럼 바꿀 부분만 알려 주세요.")
    if "상품" in text and any(w in text for w in ("이름", "상품명", "조건", "특징")) and any(
            w in text for w in ("뭘적", "어떻게적", "어떻게물", "말해야", "말하면", "어떤정보", "어떤단서", "뭐라고", "뭘알려")):
        return "DIRECT", ("상품 이름을 몰라도 돼요. 매달 넣을지 한 번에 맡길지, 금액과 기간을 알려 주세요. "
                          "특징만 기억나면 ‘아파트 관리비 혜택이 있는 통장 있어요?’처럼 물어보셔도 돼요.")
    return None

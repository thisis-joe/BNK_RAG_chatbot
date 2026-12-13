"""Read short, self-contained answers from the original lines of deposit disclosures."""
import re


def lines_of(text):
    return [re.sub(r"^[▣▶■•]\s*", "", line.strip()) for line in text.splitlines() if line.strip()]


def field(lines, *labels):
    for label in labels:
        for i, line in enumerate(lines[:-1]):
            if line.replace(" ", "") == label:
                value = lines[i + 1]
                if value not in ("구 분", "적용율", "만기지급식", "기본이율"):
                    return value
    return ""


def period_answer(product, lines):
    value = field(lines, "가입기간", "계약기간")
    value = re.sub(r"(?<=\d)\s+(?=개월|년|일)", "", value)
    match = re.fullmatch(
        r"(\d+(?:개월|년|일))\s*(?:이상)?\s*[,~∼]?\s*(\d+(?:개월|년|일))\s*(?:이하|이내)?"
        r"\s*(?:\(([^()]+)\))?", value)
    if not match:
        return None
    low, high, unit = match.groups()
    # A feature summary and the transaction table can disagree in the same PDF.
    summary = next((line for line in lines if "상품특징" in line), "")
    minimum = re.search(r"(\d+(?:개월|년|일))이상", summary.replace(" ", ""))
    if minimum and minimum[1] != low:
        return (f"{product} 설명서에 최소 가입기간이 서로 다르게 적혀 있어요.\n"
                f"- 거래 조건 표는 {low} 이상\n- 상품 특징은 {minimum[1]} 이상\n"
                "가입 전 은행에 최소 기간을 확인해 주세요.")
    answer = f"{product} 가입기간은 {low}부터 {high}까지입니다."
    if unit:
        unit = re.sub(r"\s*가입 가능$", "", unit)
        answer += f"\n{unit}로 가입할 수 있어요." if unit.endswith("단위") else f"\n{unit}"
    return answer


def early_rate_answer(product, lines):
    start = next((i for i, line in enumerate(lines) if line.replace(" ", "") == "중도해지이율"), None)
    if start is None:
        return None
    section = " ".join(lines[start:start + 24])
    if not re.search(r"기본이율\s*[xX×]\s*(?:적용[율률]|\d+%)\s*[xX×]\s*경과일수\s*/\s*계약일수", section):
        return None
    rates = re.findall(r"(\d+개월 (?:미만|이상(?:\s*~\s*(?:\d+개월 미만|만기일 전일))?))"
                       r"\s+(?:기본이율\s*[xX×]\s*)?(\d+%)", section)
    if len(rates) != 4:
        return None
    minimum = re.search(r"최저이율은?\s*([\d.]+%)", section)
    lead = f"{product} 중도해지 이율은 예치기간에 따라 달라집니다."
    if minimum:
        lead += f" 최저이율은 {minimum[1]}입니다."
    return "\n".join([lead, "계산식은 기본이율 × 적용률 × (경과일수 ÷ 계약일수)입니다.",
                      "예치기간별 적용률", *(f"- {term}  {rate}" for term, rate in rates)])


def answer_from_page(question, product, text):
    key = re.sub(r"\s+", "", question)
    lines = lines_of(text)
    if "중도해지" in key:
        return early_rate_answer(product, lines)
    if "자동재예치" in key:
        value = field(lines, "자동재예치")
        return value if value.endswith("니다.") else None
    if "일부해지" in key or "분할해지" in key:
        value = field(lines, "분할해지", "일부해지")
        if value.endswith("가능"):
            return f"{product} 분할해지는 {value}합니다."
        return None
    if "최고금리" in key or "최고이율" in key:
        value = field(lines, "최고이율")
        if "%" in value:
            return f"{product} 설명서에 기재된 최고이율입니다.\n{value}"
    if any(term in key for term in ("금리", "이율", "이자", "우대", "만기후")):
        return None
    if any(term in key for term in ("가입기간", "계약기간", "몇개월", "얼마동안", "몇년")):
        return period_answer(product, lines)
    if any(term in key for term in ("가입금액", "최소금액", "얼마부터", "납입금액", "얼마씩")):
        value = field(lines, "가입금액", "저축금액")
        match = re.fullmatch(r"(?:최소\s*)?([\d,]+[천만]?원)\s*이상\s*\((?:최고 가입금액 )?제한\s*없음\)", value)
        if match:
            return f"{product}은 최소 {match[1]}부터 가입할 수 있어요.\n가입금액의 상한은 없습니다."
        if re.fullmatch(r"최소 [\d,]+원부터 [\d,]+원 단위 가입 가능, 최고 가입금액 제한 없음\.?", value):
            return f"{product}은 {value.split(' 가입 가능')[0]}로 가입할 수 있어요.\n가입금액의 상한은 없습니다."
    if any(term in key for term in ("가입대상", "가입자격", "누구", "가입조건")):
        if field(lines, "가입대상").replace(" ", "") == "제한없음":
            return f"{product}은 가입대상에 제한이 없습니다."
    return None

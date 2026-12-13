"""Read bounded clauses from deposit disclosures without generating new terms."""
import re

# Match whole requests after removing a confirmed product. Unknown qualifiers
# (e.g. interest rates, eligibility) must stay on the general dialog path.
TOPICS = {
    "재예치": r"(?:자동)?재예치|(?:만기(?:일)?에?)?(?:알아서|자동(?:으로)?)다시(?:들어가|가입되|예치되)|만기(?:일)?에?자동연장",
    "일부 인출": r"(?:일부|분할)(?:해지|인출)|(?:돈을?|예금을?)?(?:일부만?|조금만|나눠서|나누어)(?:먼저|미리)?(?:뺄수있|인출할수있|빼도되|찾을수있)",
    "휴일 만기": r"만기(?:일)?[이가]?(?:공휴일|휴일)(?:이면|일때|인경우)(?:어떻게(?:되|해|하))?",
}
ENDING = r"(?:은|는|이|가|도)?(?:가능한가요|가능해요|가능합니까|되나요|돼요|나요|어요|해요|요|알려주세요)?"
HEADINGS = {"재예치": ("자동재예치", "재예치"),
            "일부 인출": ("분할해지", "일부해지", "분할인출", "일부인출")}


def topics(question):
    result = []
    while question:
        for name, pattern in TOPICS.items():
            match = re.match(f"(?:{pattern}){ENDING}(?:(?:와|과|그리고|하고|랑|이랑|도)(?=.)|$)", question)
            if match:
                question = question[match.end():]
                if name not in result:
                    result.append(name)
                break
        else:
            return []
    return result


def clause(body, topic):
    if topic == "휴일 만기":
        # Keep the entire bullet including any parenthesized exceptions.
        match = re.search(r"(?m)^[▶▣]\s*((?:계좌의\s*)?만기(?:일)?[이가]\s*휴일인 경우[^▶▣]{1,380}?)"
                          r"(?=\n\s*(?:휴면예금|만기\s*후\s*처리방법))", body)
        return " ".join(match[1].split()) if match else ""
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    for i, line in enumerate(lines[:-1]):
        if re.sub(r"\s+", "", line) not in HEADINGS[topic]:
            continue
        value = lines[i + 1]
        if re.sub(r"\s+", "", value) in ("불가", "가능") and i + 2 < len(lines):
            if lines[i + 2].startswith("이 예금은"):
                value = lines[i + 2]
                i += 1
        # Avoid quoting truncated rows if there is a continuation or proviso.
        if i + 2 < len(lines) and re.sub(r"\s+", "", lines[i + 2]) not in (
                "분할인출", "분할해지", "일부해지", "계약의해지", "자동재예치", "재예치"):
            continue
        if re.search(r"(?:가능|불가)(?:합니다)?[.]?$", value):
            return value
    return ""

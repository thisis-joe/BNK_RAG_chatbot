"""Generate Korean sentences around immutable disclosure values, then verify every word."""
import logging
import os
import re
from pydantic import BaseModel, Field

from conversation import infer


class Sentence(BaseModel):
    answer: str = Field(min_length=1, max_length=250)


PROMPT = """질문에 답할 때, 주어진 항목명을 주어로 쓰고 값 전체를 작은따옴표로 인용해 한국어 한 문장을 작성합니다. 괄호 속 단서, 단위, 숫자까지 반드시 그대로 복사합니다. 예시: {"answer":"가입 기간은 ‘6개월 ~ 1년 (월 단위)’입니다."}"""


COMPARE = """두 상품의 동일한 항목을 비교하는 한국어 문장 하나를 작성하세요.
항목명을 주어로, '각각' 다음에 첫째 값, 둘째 값 순으로 각각 따옴표에 넣어 인용하세요. 숫자, 단위, 단서를 빠뜨리지 마세요. 상품명은 쓰지 마세요.
예시: {"answer":"가입 기간은 각각 ‘6개월’, ‘1년 (월 단위)’입니다."}"""


def quote_pattern(value):
    quoted = re.escape("".join(value.rstrip(".").split()))
    return rf"(?:‘{quoted}’|'{quoted}'|“{quoted}”|\"{quoted}\"|{quoted})"


def verified_sentence(sentence, topic, value):
    """Validate against one complete claim. Do not normalize numbers, units or negation."""
    label = re.escape(topic.replace(" ", ""))
    if isinstance(value, tuple):
        pattern = r"각각" + quote_pattern(value[0]) + r"(?:,|와|과|및)" + quote_pattern(value[1])
    else:
        pattern = quote_pattern(value)
    compact = "".join(sentence.split())
    grammar = (r"(?:이상품의|공시상|공시에서|설명서상)?" + label +
               r"(?:은|는|이|가|에대해서는)?(?:공시(?:에|에서|상))?"
               + pattern +
               r"(?:(?:이에요|예요|입니다)|(?:으?로|이?라고)"
               r"(?:적혀|나와|안내되어|안내하고|명시되어)(?:있습니다|있어요|요))\.?")
    if not re.fullmatch(grammar, compact) or "\n" in sentence:
        return None
    return sentence.strip()


def generate(product, topic, value, question):
    if isinstance(value, tuple):
        sentence = infer(Sentence, COMPARE, dict(항목=topic, 첫째=value[0], 둘째=value[1]), 150)
    else:
        sentence = infer(Sentence, PROMPT, dict(질문=question, 항목=topic, 값=value.rstrip(".")), 110)
    # A product is optional in the generated text, but if present it must
    # match the resolved product exactly. The server supplies its canonical name.
    text = verified_sentence(sentence.answer.strip().removeprefix(product).strip(), topic, value)
    if text is None:
        return None
    # Inflect only the final predicate, after validating the complete, unmodified claim.
    text = re.sub(r"(가능|불가)입니다[.]?$", r"\1해요.", text)
    return product + " " + text


def realize(result, names, labels, question):
    """Generate a complete short claim while preserving all other verified rows."""
    if (os.getenv("RAG_REALIZE", "1") == "0" or not names or not labels
            or not result["citations"] or result["status"] not in ("OK", "INSUFFICIENT_EVIDENCE")):
        return result
    lines = result["answer"].splitlines()
    for i, line in enumerate(lines):
        # Each emitted sentence has one exact (product, topic, value) binding.
        # For comparisons use the first complete pair to introduce the table.
        if len(names) == 2 and line.startswith("|") and line.count("|") == 4:
            topic, left, right = line[1:-1].split("|")
            if topic not in labels:
                continue
            if left == right:
                product, value = "두 상품 모두", left
            else:
                product, value = f"{names[0]}, {names[1]} 순으로", (left, right)
        elif len(names) == 1 and i > 0 and " · " in line:
            topic, value = line.split(" · ", 1)
            if topic not in labels:
                continue
            product = names[0]
        else:
            continue
        values = value if isinstance(value, tuple) else (value,)
        if sum(map(len, values)) > 105 or any(not v or len(v) > 78 or
                "확인" in v or "필요해요" in v or v.endswith(("요.", "다.")) for v in values):
            continue
        try:
            text = generate(product, topic, value, question)
        except Exception as exc:
            logging.warning("Local generation failed (%s)", type(exc).__name__)
            return dict(result, status="LLM_FALLBACK")
        if not text:
            return result
        if len(names) == 2:
            lines.insert(0, text)
        else:
            lines[i] = text
            if lines[0] == product:
                lines.pop(0)
        return dict(result, answer="\n".join(lines))
    return result

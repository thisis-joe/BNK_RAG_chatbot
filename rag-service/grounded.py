"""Generate Korean sentences around immutable disclosure values, then verify every word."""
import logging
import os
import re
from pydantic import BaseModel, Field

from conversation import infer


class Sentence(BaseModel):
    answer: str = Field(min_length=1, max_length=180)


PROMPT = """질문에 답할 때, 주어진 항목명을 주어로 쓰고 값 전체를 작은따옴표로 인용해 한국어 한 문장을 작성합니다. 괄호 속 단서, 단위, 숫자까지 반드시 그대로 복사합니다. 예시: {"answer":"가입 기간은 ‘6개월 ~ 1년 (월 단위)’입니다."}"""


def verified_sentence(sentence, topic, value):
    """Validate against one complete claim. Do not normalize numbers, units or negation."""
    label = re.escape(topic.replace(" ", ""))
    quoted = re.escape("".join(value.rstrip(".").split()))
    compact = "".join(sentence.split())
    grammar = (r"(?:이상품의|공시상|공시에서|설명서상)?" + label +
               r"(?:은|는|이|가|에대해서는)?(?:공시(?:에|에서|상))?"
               rf"(?:‘{quoted}’|'{quoted}'|“{quoted}”|{quoted})"
               r"(?:(?:이에요|예요|입니다)|(?:으?로|이?라고)"
               r"(?:적혀|나와|안내되어|안내하고|명시되어)(?:있습니다|있어요|요))\.?")
    if not re.fullmatch(grammar, compact) or "\n" in sentence:
        return None
    return sentence.strip()


def generate(product, topic, value, question):
    sentence = infer(Sentence, PROMPT, dict(질문=question, 항목=topic, 값=value.rstrip(".")), 84)
    # A product is optional in the generated text, but if present it must
    # match the resolved product exactly. The server supplies its canonical name.
    text = verified_sentence(sentence.answer.strip().removeprefix(product).strip(), topic, value)
    if text is None:
        return None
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
            if topic not in labels or left != right:
                continue
            product, value = "두 상품 모두", left
        elif len(names) == 1 and i > 0 and " · " in line:
            topic, value = line.split(" · ", 1)
            if topic not in labels:
                continue
            product = names[0]
        else:
            continue
        if not value or len(value) > 70 or value.endswith(("요.", "다.")) or "확인" in value:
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

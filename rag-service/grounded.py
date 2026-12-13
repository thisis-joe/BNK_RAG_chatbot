"""Generate Korean sentences around immutable disclosure values, then verify every word."""
import logging
import os
import re
from pydantic import BaseModel, Field

from conversation import infer


class Sentence(BaseModel):
    answer: str = Field(min_length=1, max_length=180)


PROMPT = """예적금 상담원입니다. 질문에 공시 항목명과 값으로 짧은 한국어 한 문장만 답하세요.
상품명은 생략하고 항목명을 주어로 쓰세요. 값 전체를 단서까지 그대로 옮기세요. 조언이나 추측 금지.
예: {"answer":"가입 대상은 실명의 개인입니다."}"""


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
    text = verified_sentence(sentence.answer, topic, value)
    if text is None:
        return None
    return product + " " + text


def realize(result, names, labels, question):
    if (os.getenv("RAG_REALIZE", "1") == "0" or len(names) != 1 or len(labels) != 1
            or not result["citations"] or result["status"] != "OK"):
        return result
    prefix = f"{names[0]}\n{labels[0]} · "
    if not result["answer"].startswith(prefix):
        return result
    value = result["answer"][len(prefix):]
    if len(value) > 78 or "\n" in value or value.endswith(("요.", "다.")):
        return result
    try:
        text = generate(names[0], labels[0], value, question)
    except Exception as exc:
        logging.warning("Local generation failed (%s)", type(exc).__name__)
        return dict(result, status="LLM_FALLBACK")
    # A rejected generation is never counted as a successful generation.
    return dict(result, answer=text) if text else result

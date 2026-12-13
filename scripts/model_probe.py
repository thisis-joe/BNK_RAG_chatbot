"""A/B/C development probes. Run one local model at a time, never on customer history."""
import json
from pathlib import Path
import resource
from time import perf_counter

import app
from clause_index import index
from consultation import classify
from conversation import infer
from dialog_state import Consultation, update_conditions
from grounded import Sentence
import local_models


def run(path):
    bank = "BNK경남은행"
    docs = app.fetch_documents(bank)
    product = "정기예금"
    catalog = index(bank, docs, [product])[product]
    with Path(path).open("x") as out:
        def probe(stage, given, expected, call):
            start = perf_counter()
            try:
                result = call()
            except Exception as exc:
                result = {"error": type(exc).__name__}
            print(json.dumps(dict(stage=stage, given=given, expected=expected, output=result,
                                  seconds=round(perf_counter()-start, 3),
                                  peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
                             ensure_ascii=False), file=out, flush=True)
        probe("load", "GGUF", "loaded", lambda: "loaded" if local_models._model() else "failed")
        for q in ("안녕하세요! 어떤 도움을 받을 수 있나요?", "돈 모으기 너무 힘들다"):
            probe("A", q, "상품 권유 없이 인사 또는 공감", lambda:
                  infer(Sentence, "한국어 예적금 상담 도우미. 공시 검색 없이 인사·사용 안내·공감만 짧게 답하세요. 상품명이나 금융 사실을 만들지 마세요.",
                        q, 84).answer)
        for q, label in [("중간에 조금만 꺼내면요?", "일부 인출"), ("중간에 깰 수 있어?", "중도해지"),
                         ("끝나면 알아서 다시 들어가요?", "재예치"), ("누구나 들 수 있어요?", "가입대상")]:
            probe("B", q, [label], lambda: classify(q))
        s = Consultation(bank)
        for q, expected in [("매달 30", {}), ("아니 20만원, 6개월만", dict(monthly=200000, months=6))]:
            s.turn += 1
            update_conditions(s, q)
            probe("B-server", q, expected, lambda: s.conditions())
        for topic, q in [("일부 인출", "일부 인출할 수 있나요?"), ("재예치", "자동으로 갱신되나요?"),
                         ("휴일 만기", "끝나는 날이 휴일이면 어떻게 해요?")]:
            row = catalog[topic]
            scope = dict(질문=q, 근거=row.value)
            probe("C", scope, row.value, lambda:
                  infer(Sentence, "주어진 원문에만 근거해 가능 여부와 단서, 예외를 모두 담아 한국어로 간단히 설명하세요.",
                        scope, 120).answer)

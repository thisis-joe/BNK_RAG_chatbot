"""A/B/C development probes. Run one local model at a time, never on customer history."""
import json
from pathlib import Path
import resource
from time import perf_counter

import app
import clauses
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
                         ("끝나면 알아서 다시 들어가요?", "재예치"), ("누구나 들 수 있어요?", "가입대상"),
                         ("최소 몇 달은 맡겨야 하죠?", "가입기간"), ("얼마 이상 있어야 시작하나요?", "가입금액"),
                         ("한 달에 한 번씩 이자가 들어오나요?", "이자지급"), ("계약 끝나고 그냥 두면 이율은요?", "만기후이율"),
                         ("언제까지 나눠서 뺄 수 있죠?", "일부 인출"), ("빨간 날에 끝나면요?", "휴일 만기"),
                         ("폰으로 신규 되는 건가요?", "가입방법"), ("미리 접으면 어떤 손해가 있나요?", "중도해지"),
                         ("가입에 필요한 준비물은요?", "서류"), ("날씨가 어떨까요?", "기타")]:
            probe("B", q, [label] if label != "기타" else [], lambda: classify(q))
            if label != "기타":
                def with_state():
                    r = clauses.answer(bank, docs, [product], [label], {}, q)
                    return dict(status=r["status"], answer=r["answer"], ids=[c["documentId"] for c in r["citations"]])
                probe("B-fixed", dict(question=q, product=product, topic=label), "공시행 또는 부분 보류", with_state)
        s = Consultation(bank)
        for q, expected in [("매달 30", {"kind": "적금"}), ("아니 20만원, 6개월만", dict(kind="적금", monthly=200000, months=6))]:
            s.turn += 1
            update_conditions(s, q)
            probe("B-server", q, expected, lambda: s.conditions())
        for bank in ("BNK경남은행", "BNK부산은행"):
            catalog = index(bank, app.fetch_documents(bank), [product])[product]
            for topic, q in [("일부 인출", "일부 인출할 수 있나요?"), ("재예치", "자동으로 갱신되나요?"),
                             ("휴일 만기", "끝나는 날이 휴일이면 어떻게 해요?"),
                             ("가입금액", "넣을 수 있는 금액에 어떤 제한이 있나요?")]:
                row = catalog[topic]
                scope = dict(질문=q, 근거=row.value)
                probe("C", scope, row.value, lambda:
                      infer(Sentence, "주어진 원문에만 근거해 가능 여부와 단서, 예외를 모두 담아 한국어로 간단히 설명하세요.",
                            scope, 120).answer)

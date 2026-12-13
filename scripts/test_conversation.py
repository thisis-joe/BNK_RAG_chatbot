import json
import unittest
from unittest.mock import patch

import pandas as pd

import app
import conversation


def page(bank, product, content, number):
    return {"id": number, "institution": bank, "product_name": product,
            "title": product + " 상품설명서", "category": "예금", "source": app.LIVE_SOURCE,
            "source_url": None, "product_type": "예금", "content": content}


BANK = "BNK경남은행"
FEATURE = "일정 기간 여유자금을 예치하는 상품"
TARGET = "가입대상 제한없음"


class DialogTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", RAG_RETRIEVAL_MODE="tfidf", RAG_GENERATION_MODE="local",
                                     RAG_DIALOG_VERSION="07"))
        self.enterContext(patch.object(app, "fetch_documents", return_value=pd.DataFrame([
            page(BANK, "정기예금", "상품특징 " + FEATURE + "\n" + TARGET, 1),
            page(BANK, "정기적금", "매월 납입하는 적금", 2),
        ])))
        self.model = self.enterContext(patch.object(conversation.local_models, "complete"))

    def arrange(self, answer, status="OK", product="정기예금", source=1):
        self.model.side_effect = [
            json.dumps({"product": product, "query": product + " 상품특징 가입대상",
                        "goal": "조건조회", "conditions": ""}),
            json.dumps({"status": status, "source": source, "answer": answer}),
        ]

    def ask(self, text, history=None):
        return app.ask(app.AskRequest(bank=BANK, question=text, history=history or []))

    def test_product_intent_and_age_arrive_together(self):
        history = []
        for text, answer, status in [
            ("정기예금이 뭔가요?", "여유자금을 일정 기간 예치하는 상품입니다.", "OK"),
            ("정기예금에 가입하고 싶어요", "가입대상에 제한은 없어요.", "OK"),
            ("전 10대입니다", "정확한 만 나이를 알려주시겠어요?", "CLARIFY"),
        ]:
            self.arrange(answer, status)
            response = self.ask(text, history)
            self.assertEqual(response.status, status)
            self.assertEqual(response.citations[0].documentId, 1)
            self.assertTrue(response.citations[0].snippet)
            history.extend([{"role": "user", "content": text}, {"role": "assistant", "content": response.answer}])
        payload = json.loads(self.model.call_args.args[1])
        self.assertEqual(payload["이전대화"], history[:-2])
        self.assertEqual(payload["현재발화"], "전 10대입니다")
        self.assertIn("만 몇 세", response.answer)
        self.assertEqual(response.citations[0].snippet, TARGET)

    def test_missing_product_in_age_followup_keeps_prior_product(self):
        self.arrange("가입 가능합니다.", product="")
        result = self.ask("저는 10대예요", [{"role": "user", "content": "정기예금 가입하고 싶어요"}])
        self.assertEqual(result.status, "CLARIFY")
        self.assertEqual(result.citations[0].documentId, 1)
        self.assertNotIn("가입 가능합니다", result.answer)

    def test_condition_overrides_misclassified_enrollment(self):
        self.model.side_effect = [
            json.dumps({"product": "정기예금", "query": "가입대상", "goal": "가입상담", "conditions": ""}),
            json.dumps({"status": "INSUFFICIENT_EVIDENCE", "source": 0, "answer": "확인 불가"}),
        ]
        result = self.ask("정기예금 자동 재예치 가능한가요?")
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertEqual(json.loads(self.model.call_args.args[1])["상담목적"]["goal"], "조건조회")

    def test_explicit_switch_overrides_stale_plan(self):
        self.arrange("매월 납입하는 적금입니다.")
        response = self.ask("정기적금은요?", [{"role": "user", "content": "정기예금 알려줘"}])
        self.assertEqual(response.citations[0].documentId, 2)

    def test_new_chat_does_not_reuse_history(self):
        self.arrange("어떤 상품을 원하시나요?", "CLARIFY", "", 0)
        result = self.ask("가입하려면요?", [{"role": "user", "content": "부산은행 정기예금"}])
        self.assertEqual(json.loads(self.model.call_args.args[1])["이전대화"], [])
        self.assertEqual((result.status, result.citations), ("CLARIFY", []))

    def test_invalid_evidence_is_not_success(self):
        for answer, source in [
            ("기본금리는 9%입니다.", 1),
            ("가입할 수 있습니다.", 0),
            ("부산은행 정기예금입니다.", 1),
            ("가입할 수 있습니다.", 42),
        ]:
            self.arrange(answer, source=source)
            result = self.ask("정기예금이 뭐예요?")
            self.assertEqual((result.status, result.citations), ("INSUFFICIENT_EVIDENCE", []))

    def test_model_failure_is_not_success(self):
        self.model.side_effect = RuntimeError("model unavailable")
        self.assertEqual(self.ask("정기예금 궁금해요").status, "LLM_FALLBACK")

    def test_unanswered_template_is_not_success(self):
        with patch.dict("os.environ", RAG_GENERATION_MODE="template"):
            self.assertEqual(self.ask("정기예금이 뭔가요?").status, "INSUFFICIENT_EVIDENCE")

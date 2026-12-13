import unittest
from unittest.mock import patch

import pandas as pd

import app
import condition_rows


def page(bank, number, body):
    return dict(id=number, product_name="정기예금", institution=bank, category="예금",
                source=app.LIVE_SOURCE, title="상품설명서", content=body)


K = "BNK경남은행"
B = "BNK부산은행"
DOCS = pd.DataFrame([
    page(K, 1, "자동재예치\n이 예금은 만기일에 자동재예치가 불가합니다.\n분할해지\n만기일 전일까지 2회 이내 가능\n계약의 해지"),
    page(B, 2, "분할인출\n불 가\n이 예금은 나누어 인출 불가합니다."),
])


class ConditionTests(unittest.TestCase):
    def lookup(self, bank, question, history=(), docs=DOCS):
        return app.lookup_conditions({"bank": bank}, docs, question, history)

    def test_same_followup_different_bank(self):
        history = [{"role": "user", "content": "정기예금 알려줘"}]
        for bank, expected in [(K, "2회"), (B, "불가")]:
            result = self.lookup(bank, "돈을 일부만 먼저 뺄 수 있나요?", history)
            self.assertIn(expected, result["answer"])
            self.assertEqual([item["institution"] for item in result["citations"]], [bank])

    def test_compound_requires_both_rows(self):
        q = "정기예금 자동재예치와 분할해지 가능한가요?"
        result = self.lookup(K, q)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(len(result["citations"]), 1)
        self.assertIn("2회", result["citations"][0]["snippet"])
        self.assertIn("불가", result["citations"][0]["snippet"])
        self.assertEqual(self.lookup(B, q)["status"], "INSUFFICIENT_EVIDENCE")

    def test_clarify_missing_product_and_preserve_extra_questions(self):
        self.assertEqual(self.lookup(K, "만기에 알아서 다시 들어가나요?")["status"], "CLARIFY")
        self.assertIsNone(self.lookup(K, "정기예금 분할해지하면 이율은 어떻게 돼요?"))

    def test_holiday_qualifier(self):
        row = condition_rows.clause("▣ 계좌의 만기가 휴일인 경우 만기해지 적용\n (단, 1개월은 예외)\n휴면예금 및 출연", "휴일 만기")
        self.assertIn("1개월은 예외", row)
        self.assertNotIn("휴면예금", row)

    @patch.dict("os.environ", RAG_GENERATION_MODE="local")
    @patch.object(app, "fetch_documents", return_value=DOCS)
    @patch.object(app.conversation, "plan")
    def test_no_generation_for_confirmed_row(self, plan, fetch):
        result = app.ask(app.AskRequest(bank=K, question="정기예금 만기에 알아서 다시 들어가나요?"))
        plan.assert_not_called()
        self.assertEqual(result.status, "OK")
        self.assertEqual(result.citations[0].documentId, 1)

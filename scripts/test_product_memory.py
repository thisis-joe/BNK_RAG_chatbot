"""Products mentioned on separate turns must be resolved from the current signed tab."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import app
from test_consultation import B, K, pages


class ProductMemoryTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", RAG_GENERATION_MODE="local", RAG_DIALOG_VERSION="08",
                                     RAG_REALIZE="0"))
        self.fetch = self.enterContext(patch.object(app, "fetch_documents", side_effect=pages))
        self.enterContext(patch("consultation.classify", return_value=[]))
        self.enterContext(patch("continuation.infer_move", return_value="unknown"))
        self.enterContext(patch("discovery.unclear", return_value="other"))
        self.sid = str(uuid4())

    def ask(self, text, token="", bank=K):
        return app.ask(app.AskRequest(question=text, sessionId=self.sid, bank=bank, tabState=token))

    def pair(self, bank=K):
        first = self.ask("정기적금 가입기간은?", bank=bank)
        second = self.ask("정기예금의 가입기간은?", first.tabState, bank)
        self.assertEqual({c.productName for c in second.citations}, {"정기예금"})
        return second.tabState

    def test_two_separate_questions_become_a_comparison_only_on_request(self):
        for bank in (B, K):
            with self.subTest(bank=bank):
                token = self.pair(bank)
                self.assertEqual({c.productName for c in self.ask("그거 가입대상은?", token, bank).citations},
                                 {"정기예금"})
                token = self.ask("고마워요", token, bank).tabState
                result = self.ask("둘 다 가입대상은 어떻게 돼요?", token, bank)
                self.assertIn("|조건|정기적금|정기예금|", result.answer)
                self.assertIn("|가입대상|", result.answer)
                self.assertNotIn("|가입금액|", result.answer)
                self.assertEqual([c.productName for c in result.citations], ["정기적금", "정기예금"])
                next_turn = self.ask("첫 번째 상품 가입기간은요?", result.tabState, bank)
                self.assertEqual({c.productName for c in next_turn.citations}, {"정기적금"})
                second = self.ask("두 번째 상품은?", next_turn.tabState, bank)
                self.assertEqual({c.productName for c in second.citations}, {"정기예금"})

    def test_order_and_shared_topic_survive_a_singular_followup(self):
        token = self.pair()
        r = self.ask("방금 본 두 상품 나란히 비교해 줘", token)
        self.assertIn("|가입기간|", r.answer)
        self.assertNotIn("|가입금액|", r.answer)
        token = self.ask("첫 번째 상품의 가입대상은요?", token).tabState
        r = self.ask("두 번째 상품의 가입기간은?", token)
        self.assertEqual({c.productName for c in r.citations}, {"정기예금"})

    def test_old_pair_does_not_reappear_after_reset_or_an_unknown_product(self):
        token = self.pair()
        self.assertEqual(self.ask("이 두 상품 가입기간 비교해줘", token, B).status, "RESET")
        for q in ("새 상담", "가상정기예금은 가입기간이 얼마예요?"):
            switched = self.ask(q, token)
            self.assertFalse(self.ask("두 상품 가입기간 같이 보여줘", switched.tabState).citations)
        self.fetch.side_effect = lambda bank: pages(bank).iloc[:1]
        changed = self.ask("두 상품 가입기간 같이 보여줘", token)
        self.assertFalse(changed.citations)
        self.assertEqual(changed.status, "CLARIFY")

    def test_repeat_or_explicit_correction_does_not_add_a_partner(self):
        for q in ("정기적금 가입기간 다시", "아니 정기적금 말고 정기예금이요"):
            token = self.ask("정기적금 가입기간은?").tabState
            result = self.ask(q, token)
            self.assertNotIn("|조건|", result.answer)
            self.assertNotIn("|조건|", self.ask("둘을 비교해줘", result.tabState).answer)

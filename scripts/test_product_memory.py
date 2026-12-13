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

    def test_foreign_product_question_is_not_a_local_currency_menu(self):
        from test_clauses import page
        import pandas as pd
        names = ["외화보통예금", "외화당좌예금", "정기예금", "정기적금"]
        self.fetch.side_effect = None
        self.fetch.return_value = pd.DataFrame([
            page("가입방법\n창구에서 신규\n해지방법\n창구 방문\n상품특징\n개인용", number=i, name=n)
            for i, n in enumerate(names, 1)])
        first = self.ask("외화보통예금은 모바일로 만들 수 있어요?")
        self.assertEqual({c.productName for c in first.citations}, {names[0]})
        second = self.ask("외화당좌예금은 어떤 종류가 있어?", first.tabState)
        self.assertNotIn("정기예금", second.answer)
        second = self.ask("외화당좌예금은 어느 지점에서 개설하나요?", first.tabState)
        result = self.ask("두 상품 모두 앱으로 열고 닫을 수 있나요?", second.tabState)
        self.assertIn("|가입방법|", result.answer)
        self.assertIn("|해지방법|", result.answer)
        self.assertEqual({c.productName for c in result.citations}, set(names[:2]))

    def test_late_payments_do_not_change_the_contract(self):
        from tab_state import restore
        token = self.ask("정기적금 1년 가입기간은?").tabState
        result = self.ask("두 달 밀렸어요", token)
        state = restore(result.tabState, self.sid, K)
        self.assertEqual((state.get("months"), state.get("delay_months")), (12, 2))
        self.assertNotIn("가입기간 ·", result.answer)
        result = self.ask("그럼 만기가 늦어져요?", result.tabState)
        self.assertIn("2개월", result.answer)
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertNotIn("만기후이율", result.answer)
        self.assertIn("12개월", self.ask("내 조건은?", result.tabState).answer)
        other = self.ask("정기예금 가입기간 알려줘", result.tabState)
        self.assertIsNone(restore(other.tabState, self.sid, K).get("delay_months"))

    def test_rate_and_monthly_payment_are_separate(self):
        from test_clauses import page
        import pandas as pd
        self.fetch.side_effect = None
        self.fetch.return_value = pd.DataFrame([
            page("기본이율\n무이자\n이자지급\n해당사항 없음", name="가상돈통장")])
        first = self.ask("가상돈통장도 이자가 붙어요?")
        self.assertIn("무이자", first.answer)
        self.assertIn("무이자", first.citations[0].snippet)
        second = self.ask("월이자로 받아요?", first.tabState)
        self.assertIn("이자지급", second.answer)
        self.assertNotIn("기본금리", second.answer)

    def test_return_after_naming_one_side_of_table(self):
        token = self.ask("정기적금과 정기예금 가입기간 비교해줘").tabState
        for pick in ("정기예금의 가입대상은?", "두 번째 가입대상은?"):
            single = self.ask(pick, token)
            self.assertEqual({c.productName for c in single.citations}, {"정기예금"})
            for ask in ("다시 각각 가입기간 알려주세요", "두 상품의 가입기간 비교해줘",
                        "둘 다 가입기간은?", "각 상품 가입기간도 알려줘"):
                with self.subTest(pick=pick, ask=ask):
                    result = self.ask(ask, single.tabState)
                    self.assertIn("|조건|정기적금|정기예금|", result.answer)
                    self.assertEqual({c.productName for c in result.citations}, {"정기예금", "정기적금"})

    def test_pair_is_not_a_default_for_an_attribute_list_or_a_replacement(self):
        token = self.ask("정기적금과 정기예금 가입기간 비교해줘").tabState
        one = self.ask("정기예금 가입기간은?", token)
        result = self.ask("가입기간이랑 가입대상을 각각 알려줘", one.tabState)
        self.assertEqual({c.productName for c in result.citations}, {"정기예금"})
        other = self.ask("정기예금 말고 정기적금 가입기간은?", token)
        self.assertNotIn("|조건|", self.ask("두 상품 가입기간은?", other.tabState).answer)

    def test_age_threshold_is_a_question_about_the_product(self):
        token = self.ask("정기적금 가입대상이 궁금해요. 저는 만 21살입니다").tabState
        result = self.ask("만 29세 이하만 되나요?", token)
        self.assertIn("가입대상", result.answer)
        self.assertEqual({c.productName for c in result.citations}, {"정기적금"})
        self.assertIn("21세", self.ask("제 나이 기억해?", result.tabState).answer)

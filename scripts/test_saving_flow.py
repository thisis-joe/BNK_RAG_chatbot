"""Synthetic signed-tab conversations. Neither classifier nor model output supplies amounts."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
import app
import tab_state
from test_clauses import B, K, page


def catalog(bank):
    return pd.DataFrame([page(f"상품특징\n{kind} 상품\n가입대상\n제한없음\n가입기간\n6개월 이상 36개월 이하\n가입금액\n{amount}",
                              i, "정기" + kind, bank)
                         for i, (kind, amount) in enumerate([("예금", "100만원 이상"), ("적금", "월 1만원 이상 50만원 이하")], 1)])


class SavingFlowTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", RAG_DIALOG_VERSION="08", RAG_GENERATION_MODE="local", RAG_REALIZE="0"))
        self.enterContext(patch.object(app, "fetch_documents", side_effect=catalog))
        self.model = self.enterContext(patch("conversation.classify_with_budget", return_value=None))
        self.sid = str(uuid4())
        self.bank = K
        self.token = ""

    def ask(self, question):
        r = app.ask(app.AskRequest(question=question, bank=self.bank, sessionId=self.sid, tabState=self.token))
        self.token = r.tabState or ""
        self.state = tab_state.restore(self.token, self.sid, self.bank)
        self.assertNotIn(r.status, ("FALLBACK", "LLM_FALLBACK"))
        self.assertTrue(all(c.institution == self.bank for c in r.citations))
        return r

    def test_question_is_distinct_from_last_evidence(self):
        for bank in (B, K):
            self.bank, self.token = bank, ""
            self.ask("상품 종류 보여주세요")
            before = self.token
            choose = self.ask("저한테 맞게 골라주세요")
            one = self.token
            self.assertIn("매달", choose.answer)
            self.ask("응")
            self.assertIsNone(self.state.get("kind"))
            self.token = before
            confused = self.ask("뭘 골라야 할지 헷갈려요")
            self.assertFalse(self.token == one, "two different prompts produced identical state")
            self.assertIn("있", confused.answer)
            self.assertTrue(self.state.last["citations"])
            self.assertIn("얼마", self.ask("ㅇㅇ").answer)
            self.assertIsNone(self.state.get("lump"))
            self.assertIn("기간", self.ask("850만원을 맡길게").answer)
            self.assertEqual(self.state.get("lump"), 8500000)

    def test_holding_is_not_a_deposit_and_a_plan_can_have_two_parts(self):
        for bank in (B, K):
            self.bank, self.token = bank, ""
            self.ask("예적금 상품 보기")
            self.ask("잘 모르겠어요. 골라주세요")
            self.ask("네")
            self.ask("예전에 2억 7천만원 모아뒀어요")
            self.assertEqual(self.state.get("held"), 270000000)
            self.assertIsNone(self.state.get("lump"))
            self.ask("일부는 맡기고 매달 조금씩 더 모을 거야")
            self.assertEqual(self.state.get("kind"), "병행")
            self.assertIn("매달", self.ask("그중 600만 원만 예치할래").answer)
            self.ask("월 23만원")
            result = self.ask("기간은 일 년")
            self.assertEqual({c.productName for c in result.citations}, {"정기예금", "정기적금"})
            self.assertIn("6,000,000", result.answer)
            self.assertIn("230,000", result.answer)
            self.assertNotIn("270,000,000", result.answer)
            remembered = self.ask("내 조건 다시 알려줘").answer
            for value in ("270,000,000", "6,000,000", "230,000"):
                self.assertIn(value, remembered)
            self.ask("새 상담")
            self.assertNotIn("270,000,000", self.ask("내 조건은?").answer)

    def test_compound_amounts_and_explicit_roles(self):
        self.ask("목돈 410만원과 매달 16만원을 병행하고 12개월로 할게요")
        self.assertEqual(self.state.get("kind"), "병행")
        self.assertEqual((self.state.get("lump"), self.state.get("monthly")), (4100000, 160000))
        self.ask("보유액은 840만원이야")
        self.assertEqual((self.state.get("held"), self.state.get("monthly")), (8400000, 160000))
        self.ask("매달 39만원은 낼 수 없어요")
        self.assertEqual(self.state.get("monthly"), 160000)

    def test_goal_and_balance_coexist_without_a_unit_or_currency_guess(self):
        self.ask("최종 목표는 4천조원")
        self.assertEqual(self.state.get("savings_goal"), 4000000000000000)
        self.ask("이미 3조 정도 모아 놨어요")
        self.assertEqual(self.state.get("held"), 3000000000000)
        self.assertIsNone(self.state.get("lump"))
        self.assertIn("통화", self.ask("I've saved 2.5 million").answer)
        self.assertEqual(self.state.get("held"), 3000000000000)
        self.ask("KRW")
        self.assertEqual(self.state.get("held"), 2500000)
        self.assertEqual(self.state.get("savings_goal"), 4000000000000000)
        self.ask("I have 8 million USD")
        self.assertEqual(self.state.get("held"), 2500000)

    def test_repair_does_not_loop_or_drop_previous_facts(self):
        self.ask("모아 놓은 돈은 760만원이에요")
        self.ask("한 번에 맡기고 매달 저축도 할게")
        a = self.ask("이미 얘기했잖아요")
        b = self.ask("이미 얘기했잖아요")
        self.assertNotEqual(a.answer, b.answer)
        self.assertIn("7,600,000", b.answer)
        self.assertIsNone(self.state.get("lump"))
        self.assertTrue(self.ask("정기예금 가입기간 알려줘").citations)

    def test_rejects_unsupported_amounts_and_changes_in_ownership(self):
        self.ask("매월 17만 원")
        self.ask("보유한 돈은 610만원")
        self.assertEqual((self.state.get("monthly"), self.state.get("held")), (170000, 6100000))
        for text in ("부모님이 모은 돈은 1억원", "I have 2 million dollars", "모은 돈이 2억 5천이면 어떨까?",
                     "매월 60만원은 부담할 수 없어요"):
            self.ask(text)
            self.assertEqual((self.state.get("monthly"), self.state.get("held")), (170000, 6100000))

    def test_reclassifying_a_target_needs_a_deposit_decision(self):
        self.ask("목표는 930만원입니다")
        self.ask("이미 가진 돈이에요")
        self.assertEqual(self.state.get("held"), 9300000)
        self.assertIsNone(self.state.get("lump"))
        self.assertIsNone(self.state.get("savings_goal"))

    def test_same_input_roles_in_two_languages(self):
        for turns in (("수중에 850만원 있어요", "일부는 맡기고 매달 저축할래요", "500만원", "월 24만원", "1년"),
                      ("I have 8.5 million won", "Deposit some and save monthly", "KRW 5000000",
                       "240000 won per month", "12 months")):
            self.token = ""
            for text in turns:
                result = self.ask(text)
            self.assertEqual(self.state.get("held"), 8500000)
            self.assertEqual(self.state.conditions(), dict(lump=5000000, monthly=240000, kind="병행", months=12))
            self.assertEqual({c.productName for c in result.citations}, {"정기예금", "정기적금"})

    def test_a_refused_payment_does_not_replace_a_single_candidate_budget(self):
        self.ask("매달 17만원씩 1년")
        self.ask("월 70만원은 못 내겠어요")
        self.assertEqual(self.state.get("monthly"), 170000)

    def test_classification_failure_cannot_empty_or_replace_the_previous_plan(self):
        self.ask("매달 18만원씩 1년")
        self.ask("정기예금 가입기간은?")
        saved = self.state.conditions()
        self.model.side_effect = RuntimeError("offline")
        outcome = self.ask("그럴 때는 어떻게 하나요?")
        self.assertFalse(outcome.citations)
        self.assertEqual(self.state.conditions(), saved)
        self.assertIn("180,000", self.ask("내 조건 기억해?").answer)

    def test_product_question_cancels_only_the_open_prompt(self):
        self.ask("제게 맞는 걸 추천해 주세요")
        self.ask("예금이랑 적금 둘 다요")
        self.ask("정기예금 가입기간은?")
        self.assertFalse((self.state.get("pending") or "").startswith("plan."))
        self.assertTrue(self.ask("근거 보여줘").citations)

    def test_reported_or_impossible_amounts_cannot_replace_my_budget(self):
        self.ask("매월 13만 원이요")
        for phrase in ("제 누나는 2천만원을 모았어요", "My brother has saved KRW 3 million",
                       "KRW 900000 per month is impossible"):
            self.ask(phrase)
            self.assertIsNone(self.state.get("held"))
            self.assertEqual(self.state.get("monthly"), 130000)
        self.ask("친구는 9억을 모았는데 저는 2천 520만원을 모아 놨어요")
        self.assertEqual(self.state.get("held"), 25200000)

    def test_amount_modifiers_may_precede_or_follow_the_number(self):
        for text in ("420만원은 맡기고 매월 25만원씩 모을게요",
                     "Deposit KRW 4.2 million and save 250000 won each month"):
            self.token = ""
            self.ask(text)
            self.assertEqual(self.state.conditions(), dict(kind="병행", lump=4200000, monthly=250000))
            self.ask("I also have 400 dollars")
            self.assertTrue(self.ask("one year").citations)

    def test_field_order_does_not_change_the_selected_contracts(self):
        # Same facts, all 24 input orders, both languages, both catalogues.
        from itertools import permutations
        for bank in (B, K):
            for labels in (("보유금 870만원", "목표 2600만원", "예치 510만원", "매월 32만원"),
                           ("I have KRW 8.7 million", "goal KRW 26 million",
                            "deposit 5100000 won", "320000 won a month")):
                for order in permutations(labels):
                    with self.subTest(bank=bank, order=order):
                        self.bank, self.token = bank, ""
                        self.ask("추천해 주세요")
                        self.ask("둘 다")
                        for label in order:
                            self.ask(label)
                        result = self.ask("1년")
                        self.assertEqual(self.state.get("held"), 8700000)
                        self.assertEqual(self.state.get("savings_goal"), 26000000)
                        self.assertEqual(self.state.conditions(), dict(kind="병행", lump=5100000,
                                                                       monthly=320000, months=12))
                        self.assertEqual({c.productName for c in result.citations}, {"정기예금", "정기적금"})

    def test_conditional_term_keeps_the_selected_contract(self):
        self.ask("정기적금 가입금액은 얼마인가요?")
        result = self.ask("매달 28만원씩 2년이면요?")
        self.assertEqual({c.productName for c in result.citations}, {"정기적금"})
        self.assertEqual(self.state.get("months"), 24)
        self.ask("매달 41만원은 못 내는데요?")
        self.assertEqual(self.state.get("monthly"), 280000)

    def test_rejected_changes_resume_the_missing_field(self):
        self.ask("매달 31만원씩 모을게요")
        replies = [self.ask(q).answer for q in ("아빠는 매월 82만원", "동생은 매월 35만원")]
        self.assertNotEqual(*replies)
        for answer in replies:
            self.assertIn("310,000", answer)
            self.assertNotIn("실제 사용할 금액", answer)
        self.assertTrue(self.ask("1년").citations)

    def test_explicit_goal_only_needs_a_saving_method(self):
        result = self.ask("저축 목표는 4500만원이에요")
        self.assertIn("목표 45,000,000원", result.answer)
        self.assertEqual(self.state.get("pending"), "plan.method")
        self.ask("둘 다요")
        self.assertEqual(self.state.get("kind"), "병행")

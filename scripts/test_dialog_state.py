import unittest
from unittest.mock import patch

from dialog_state import Consultation, Sessions, direct, update_conditions


class SessionTest(unittest.TestCase):
    def test_isolation_expiration_and_reset(self):
        store = Sessions(capacity=2, ttl=10)
        with patch("dialog_state.monotonic", return_value=0):
            with store.open("a", "K") as s:
                s.turn = 1
                s.set("age", "만 17살")
            with store.open("b", "K") as s:
                self.assertFalse(s.facts)
            with store.open("a", "K") as s:
                self.assertEqual(s.get("age"), "만 17살")
            with store.open("a", "B") as s:
                self.assertFalse(s.facts)
            with store.open("a", "K") as s:
                self.assertFalse(s.facts)
                s.turn = 1
                s.set("monthly", 200000)
        with store.open("a", "K") as s:
            self.assertFalse(s.facts)
            s.set("age", "10대")
            self.assertEqual(direct(s, "됐어, 다시 시작하자")[0], "RESET")
            self.assertFalse(s.facts)

    def test_source_and_units(self):
        s = Consultation("K", turn=1)
        self.assertTrue(update_conditions(s, "매달 30"))
        self.assertIsNone(s.get("monthly"))
        s.turn += 1
        self.assertFalse(update_conditions(s, "아니 20만원, 6개월만"))
        self.assertEqual(s.conditions(), dict(monthly=200000, months=6, kind="적금"))
        self.assertEqual(s.facts["monthly"].turn, 2)
        update_conditions(s, "목돈 1,000만 원 1년 6개월")
        self.assertEqual(s.get("monthly"), 200000)
        self.assertEqual(s.get("lump"), 10000000)
        self.assertEqual(s.get("months"), 18)
        update_conditions(s, "전 10대입니다")
        update_conditions(s, "네 만 17살이에요")
        self.assertEqual(s.get("age"), "만 17세")

    def test_financial_intent_wins(self):
        s = Consultation("K")
        for q in ["안녕", "돈 모으기 너무 힘들다", "감사합니다", "어떤 도움을 받을 수 있나요?"]:
            self.assertEqual(direct(s, q)[0], "DIRECT")
        for q in ["안녕 정기예금 중간에 깰 수 있어?", "감사해 근데 가입은?", "가입방법도 도와줘"]:
            self.assertIsNone(direct(s, q))

    def test_duration_correction_and_explicit_korean_count(self):
        state = Consultation("K", turn=1)
        update_conditions(state, "만 스물세 살이고 아홉 달만요")
        self.assertEqual(state.conditions(), {"age": "만 23 세", "months": 9})
        update_conditions(state, "1년 말고 3개월")
        self.assertEqual(state.get("months"), 3)
        update_conditions(state, "반년 동안 한 달에 3만원")
        self.assertEqual((state.get("months"), state.get("monthly")), (6, 30000))
        update_conditions(state, "2026년생")
        self.assertEqual(state.get("months"), 6)

    def test_combined_units_are_not_silently_reduced_to_the_last_digit(self):
        state = Consultation("K", turn=1)
        update_conditions(state, "매달 12만 3천원, 일 년 반")
        self.assertEqual(state.conditions(), dict(monthly=123000, kind="적금", months=18))

    def test_different_terms_do_not_silently_select_a_rate(self):
        s = Consultation("K", turn=1)
        update_conditions(s, "3년 6개월")
        self.assertEqual(s.get("months"), 42)
        update_conditions(s, "5년 중 처음 2년 금리")
        self.assertIsNone(s.get("months"))
        self.assertTrue(s.get("ambiguous_term"))
        update_conditions(s, "2년 대신 6개월")
        self.assertEqual(s.get("months"), 6)
        self.assertFalse(s.get("ambiguous_term"))
        update_conditions(s, "1년 즉 12개월")
        self.assertEqual(s.get("months"), 12)

    def test_amount_roles_do_not_replace_the_plan(self):
        from intake import summary
        s = Consultation("K", turn=1)
        update_conditions(s, "매달 17만원씩 1년")
        s.turn += 1
        update_conditions(s, "평잔은 500만원, 카드 실적 43만원이에요")
        self.assertEqual(s.get("monthly"), 170000)
        self.assertIsNone(s.get("lump"))
        self.assertEqual(s.get("평균 잔액"), 5000000)
        self.assertEqual(s.get("카드 실적"), 430000)
        s.turn += 1
        update_conditions(s, "월급은 300만원이고 월 20만원씩 모으려고요. 목표는 240만원")
        self.assertEqual(s.get("monthly"), 200000)
        self.assertEqual(s.get("savings_goal"), 2400000)
        self.assertIn("월급 3,000,000원", summary(s))
        self.assertEqual(s.facts["카드 실적"].turn, 2)
        s.reset()
        self.assertEqual(summary(s), "")

    def test_spoken_age_needs_context(self):
        s = Consultation("K", turn=1)
        update_conditions(s, "만 열여덟이에요")
        self.assertIsNone(s.get("age"))
        update_conditions(s, "10대예요")
        update_conditions(s, "아직 만 열여덟이에요")
        self.assertEqual(s.get("age"), "만 18세")

    def test_age_limit_or_someone_elses_age_does_not_change_my_age(self):
        state = Consultation("K", turn=1)
        update_conditions(state, "저는 만 26살입니다")
        for text in ("만 35세 이하만 가능한가요?", "만 15세부터라고요?", "미성년자도 되나요?",
                     "만 22세 이상 40세 미만이라는데", "우리 아이는 만 8살이에요", "만 17세 자녀 계좌라면요?"):
            with self.subTest(question=text):
                update_conditions(state, text)
                self.assertEqual(state.get("age"), "만 26세")
        update_conditions(state, "아니 제가 만 25살이고 아이는 3살이에요")
        self.assertEqual(state.get("age"), "만 25세")

    def test_spoken_age_in_previous_eligibility_context(self):
        state = Consultation("K", turn=1)
        state.set("topics", ["가입대상"])
        update_conditions(state, "정정할게요. 만 스물다섯이에요")
        self.assertEqual(state.get("age"), "만 25세")
        update_conditions(state, "만 서른 이하라는 말인가요?")
        self.assertEqual(state.get("age"), "만 25세")

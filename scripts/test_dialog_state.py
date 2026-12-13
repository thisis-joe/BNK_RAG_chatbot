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

from unittest import TestCase
import pandas as pd

from clause_index import key
from clauses import answer
from test_clauses import K, page


class FocusTests(TestCase):
    def ask(self, body, question="정기예금 산책인증 우대금리"):
        return answer(K, pd.DataFrame([page("우대이율\n" + body)]), ["정기예금"], ["우대금리"], {}, question)

    def test_preserve_exception_and_global_conditions_in_separate_quotes(self):
        intro = "① 산책인증 우대이율\n월 6회 인증 시 0.20%p\n※ 단, 가입한 달은 제외"
        other = "② 헌혈 우대이율\n" + "다른 항목의 세부 설명 " * 30
        note = "☞ 중도해지 시 우대이율은 지급하지 않습니다."
        r = self.ask("\n".join((intro, other, note)))
        self.assertEqual(r["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("제외”\n“☞ 중도해지", r["answer"])
        self.assertIn("0.20%p", r["answer"])
        self.assertNotIn("헌혈", r["answer"])
        self.assertIn(key(other), key(r["citations"][0]["snippet"]))

    def test_partner_network_stays_in_source_only(self):
        body = "부산은행 ATM 인출수수료 면제 " + "세부 항목별 우대이율 " * 21
        r = self.ask(body)
        self.assertNotIn("부산은행", r["answer"])
        self.assertIn("부산은행", r["citations"][0]["snippet"])

    def test_incomplete_or_ambiguous_item_stays_in_evidence(self):
        intro = "① 산책인증 우대이율\n월 6회 인증 시 0.20%p"
        more = "세부 조건 안내 " * 50
        for rest in ("\n② 다른 조건\n단, " + more, "\n② 산책인증 우대이율\n" + more,
                     "\n다만\n② 다른 조건\n" + more):
            self.assertNotIn("0.20%p", self.ask(intro+rest)["answer"])

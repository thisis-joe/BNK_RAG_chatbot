"""Synthetic layout and safety cases. No product fixtures or database needed."""
import unittest

import pandas as pd

from clause_index import index, rank
from clauses import answer
from test_clauses import K, page


class DisclosureTests(unittest.TestCase):
    def rows(self, *pages):
        self.docs = pd.DataFrame(page(body, number=i, name="연습적금") for i, body in enumerate(pages, 1))
        rows = index(K, self.docs)["연습적금"]
        for clause in rows.values():
            for span in clause.spans:
                self.assertTrue(span.text)
                self.assertEqual(span.text, span.row.content[span.start:span.end])
        return rows

    def ask(self, *topics, **slots):
        return answer(K, self.docs, ["연습적금"], list(topics), slots, "")

    def test_split_and_inline_cells(self):
        rows = self.rows("가입\n(월불입)\n금액 ▣ 2만원부터 (천원 단위)\n계약기간 ▣ 7개월\n"
                         "거래방법\n▪ 신규 : 창구 ▪ 해지 : 인터넷\n이자지급\n시기\n▪ 만기\n원금 및\n이자\n지급제한")
        self.assertEqual(rows["가입금액"].value, "▣ 2만원부터 (천원 단위)")
        self.assertEqual(rows["이자지급"].value, "▪ 만기")
        out = self.ask("가입금액", "가입방법")
        self.assertIn("월 불입액", out["answer"])
        self.assertNotIn("인터넷", out["answer"])
        self.assertIn("인터넷", out["citations"][-1]["snippet"])

    def test_additional_limit_and_shared_heading(self):
        rows = self.rows("가입금액\n5천원 이상\n저축한도\n후반기에는 월 40만원까지\n"
                         "적립방법\n자유적립식\n자동이체\n휴일이면 다음 영업일\n판매한도\n300좌")
        self.assertIn("후반기", rows["가입금액"].value)
        self.assertEqual(len(rows["가입금액"].spans), 2)
        self.assertEqual(rows["자동이체"].value, "휴일이면 다음 영업일")
        self.assertNotIn("휴일 만기", rows)
        rows = self.rows("가입금액\n및\n가입기간\n▣ 월 3만원\n▣ 7개월\n※ 선납 불가")
        self.assertEqual(rows["가입금액"].spans, rows["가입기간"].spans)
        self.assertIn("선납 불가", rows["가입기간"].value)

    def test_page_boundary_repeated_heading_and_list(self):
        rows = self.rows("우대금리\n① 첫 조건\n1\n상품 개요 및 특징",
                         "2 / 4\n② 다음 조건\n우대금리\n※ 둘 다 충족해야 함",
                         "3 / 4\n단, 해지 시 제외\n특별중도해지\n가. 증빙 제출",
                         "4 / 4\n나. 승인 필요\n분할해지\n불가\n예금담보대출\n가능")
        self.assertIn("②", rows["우대금리"].value)
        self.assertIn("둘 다", rows["우대금리"].value)
        self.assertIn("제외", rows["우대금리"].spans[-1].text)
        self.assertNotIn("상품 개요", rows["우대금리"].value)
        self.assertIn("승인", rows["특별중도해지"].value)
        self.assertEqual(rows["일부 인출"].value, "불가")

    def test_subtable_and_summary_do_not_override_conditions(self):
        rows = self.rows("연습 요약 상품설명서\n가입대상\n개인",
                         "연습 상품설명서\n가입대상\n개인 (직원 제외)\n가입기간\n7개월\n"
                         "특판 이벤트\n가입기간\n4개월\n가입대상\n회원\n만기이자\n계산식")
        self.assertEqual(rows["가입대상"].value, "개인 (직원 제외)")
        self.assertEqual(rows["가입기간"].value, "7개월")
        self.assertIn("4개월", rows["특판"].value)
        self.assertNotIn("계산식", rows["특판"].value)

    def test_mismatched_import_and_broken_chunks(self):
        bad = page("가입금액\n1만원")
        bad["content"] = bad["content"].replace("[페이지] 1", "[페이지] 2")
        self.assertFalse(index(K, pd.DataFrame([bad])))
        bad = [page("가입대상\n개인"), page("단, 거주자만 가능", part=3)]
        self.assertFalse(list(rank(index(K, pd.DataFrame(bad)), ["정기예금"], ["가입대상"])))

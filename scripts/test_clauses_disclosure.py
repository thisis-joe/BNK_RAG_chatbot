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

    def test_transposed_and_parallel_rates(self):
        self.rows("계약기간\n4개월, 8개월\n기본이율\n(연, 세전)\n가입기간\n4개월\n8개월\n기본이율\n1.15%\n1.35%")
        self.assertIn("연 1.35%", self.ask("기본금리", months=8)["answer"])
        self.rows("계약기간\n4개월~8개월\n기본이율\n구분\n기본이율\n구분\n기본이율\n"
                  "4개월\n연 1.4%\n6개월~8개월 미만\n연 1.6%\n5개월\n연 1.5%\n8개월\n연 1.8%")
        self.assertIn("연 1.6%", self.ask("기본금리", months=7)["answer"])

    def test_rate_payment_style_and_bonus_columns(self):
        self.rows("계약기간\n7개월\n기본이율\n(연, 세전)\n계약기간\n기본이율\n우대이율\n최대이율\n"
                  "7개월\n1.50%\n2.00%\n3.50%")
        result = self.ask("기본금리", months=7)["answer"]
        self.assertIn("1.50%", result)
        self.assertNotIn("3.50%", result)
        self.assertNotIn("2.00%", result)
        self.rows("계약기간\n7개월\n기본이율\n구분\n기본이율\n정기적립식\n7개월\n연 1.2%\n자유적립식\n7개월\n연 1.1%")
        result = self.ask("기본금리", months=7)["answer"]
        self.assertIn("정기적립식 연 1.2%", result)
        self.assertIn("자유적립식 연 1.1%", result)

    def test_rate_units_notes_and_missing_cells(self):
        for value in ["7개월\n연 1.8%p", "7개월\n1.8%", "7개월\n연 1.8%\n9개월\n2.4",
                      "기본이율\n7개월\n1.8", "계약기간\n7개월\n연이율\n1.8",
                      "7개월\n연 1.8%\n※ 신규 고시 후 7개월 제외",
                      "(연%, 세전)\n계약기간\n7개월\n9개월\n기본이율\n1.8",
                      "만기일시지급식\n기본이율\n월이자지급식\n기본이율\n7개월\n연 1.8%\n9개월\n연 2.4%"]:
            with self.subTest(value=value):
                self.rows("가입기간\n7개월, 9개월\n기본이율\n" + value)
                self.assertEqual(self.ask("기본금리", months=7)["status"], "INSUFFICIENT_EVIDENCE")

    def test_rates_repeat_on_later_page(self):
        self.rows("가입기간\n4개월~8개월\n기본이율\n(연%, 세전)\n계약기간\n기본이율\n4개월 이상\n1.4",
                  "페이지 2/2\n계약기간\n기본이율\n6개월 이상\n1.6\n우대금리\n지점 가입 시 연 0.01%p")
        self.assertIn("연 1.6%", self.ask("기본금리", months=7)["answer"])

    def test_signup_restrictions_and_deposit_limits_are_not_optional(self):
        self.rows("가입대상\n개인\n가입제한\n기존 회원만 가능\n가입금액\n제한 없음\n"
                  "입금한도\n월 70만원\n단, 결산 이자는 제외\n자동이체\n매주 금요일")
        out = self.ask("가입대상", "가입금액")
        self.assertIn("기존 회원만", out["answer"])
        self.assertIn("월 70만원", out["answer"])
        self.assertIn("결산 이자는 제외", out["answer"])
        self.assertNotIn("금요일", out["answer"])
        self.assertEqual(len(out["citations"]), 4)

    def test_distinct_withdrawal_rows_and_markers(self):
        self.rows("부분 인출\n최초 납입금 제외 1회 가능\n분할해지\nX\n불가")
        out = self.ask("일부 인출")
        self.assertEqual(out["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("부분인출", out["answer"])
        self.assertIn("분할해지", out["answer"])
        self.assertEqual(len(out["citations"]), 2)
        for clause in ("X\n가능", "O\n불가", "가능\n할 수 없습니다", "가능\n단,"):
            self.rows("분할인출\n" + clause)
            self.assertFalse(self.ask("일부 인출")["citations"])

    def test_holiday_context_and_separate_termination(self):
        self.rows("자동만기해지\nO\n만기일이 공휴일이면 다음 영업일에 해지\n중도해지이율\n연 0.3%\n"
                  "특별중도해지\n지정 사유인 경우 우대 가능")
        out = self.ask("휴일 만기", "중도해지")
        self.assertIn("자동만기해지 시", out["answer"])
        self.assertIn("특별중도해지", out["answer"])
        self.assertEqual(len(out["citations"]), 3)
        self.assertEqual(out["status"], "INSUFFICIENT_EVIDENCE")

    def test_qualified_long_clause_keeps_citations_without_overclaiming(self):
        self.rows("가입기간\n9개월\n우대금리\n우대이율은 만기해지 시 제공되며, 중도해지 시에는 제공하지 않습니다.\n"
                  "최고 우대이율 0.80%p\n" + "적용 여부는 실적별로 다릅니다. " * 25 +
                  "\n단, 특별중도해지는 예외입니다.")
        out = self.ask("가입기간", "우대금리")
        self.assertIn("9개월", out["answer"])
        self.assertNotIn("0.80%", out["answer"])
        self.assertIn("답변근거", out["answer"])
        self.assertIn("특별중도해지", out["citations"][-1]["snippet"])
        self.assertEqual(out["status"], "INSUFFICIENT_EVIDENCE")

    def test_inline_special_product_and_amount_unit(self):
        self.rows("▶ 상품특징 : 매월 자동이체로 적립 가능\n• 가 입 자 격 : 거주자\n"
                  "• 가입금액 : 최초 3만원 이상\n• 의무가입기간 : 9개월 이상\n• 세제혜택 : 해당 없음")
        out = self.ask("가입금액", "가입기간", "가입대상")
        self.assertIn("최초 3만원", out["answer"])
        self.assertNotIn("매월", out["answer"])
        self.assertIn("거주자", out["answer"])
        self.assertIn("9개월 이상", out["answer"])

    def test_fixed_term_and_demand_rate_do_not_prompt_for_months(self):
        self.rows("가입기간\n9개월\n기본이율\n연 1.23%")
        self.assertIn("9개월 공시 기준 연 1.23%", self.ask("기본금리")["answer"])
        self.rows("기본이율\n▣ 연 0.12% (저축예금)")
        out = self.ask("기본금리")
        self.assertIn("연 0.12% (저축예금)", out["answer"])
        self.assertNotIn("개월", out["answer"])

    def test_conflicting_inline_rows_and_mixed_table(self):
        rows = self.rows("• 가입기간 : 3개월\n• 가입기간 : 5개월\n신규초입금\n3만원\n개설보증금\n2만원\n"
                         "적용이율\n구 분\n기본\n우대\n연 1.1%\n0.2%p")
        self.assertNotIn("가입기간", rows)
        self.assertEqual(rows["신규초입금"].value, "3만원")
        out = self.ask("적용이율")
        self.assertNotIn("1.1%", out["answer"])
        self.assertIn("0.2%p", out["citations"][0]["snippet"])

import unittest

from deposit_answer import answer_from_page


class DisclosureAnswerTest(unittest.TestCase):
    def test_period_excludes_unrelated_rows(self):
        text = "가입대상\n제한없음\n가입기간\n1개월 이상 5년 이내 (월 단위 또는 일 단위 가입 가능)\n기본이율"
        self.assertEqual(answer_from_page("가입기간은?", "정기예금", text),
                         "정기예금 가입기간은 1개월부터 5년까지입니다.\n월 단위 또는 일 단위로 가입할 수 있어요.")

    def test_period_with_pdf_spacing(self):
        answer = answer_from_page("몇 개월?", "정기예금", "계약기간\n▣ 1 개월 이상 ~ 60 개월 이하 (월 단위)")
        self.assertIn("1개월부터 60개월까지", answer)

    def test_conflicting_minimum(self):
        text = "▶ 상품특징 : 6개월 이상 5년 이내\n가입기간\n1개월 이상, 5년 이내 (월 단위)"
        self.assertIn("서로 다르게", answer_from_page("가입기간", "정기적금", text))

    def test_amount_preserves_minimum(self):
        text = "가입금액\n최소 1천원 이상 (최고 가입금액 제한없음)"
        self.assertIn("최소 1천원", answer_from_page("가입금액", "정기적금", text))

    def test_no_rate_from_incomplete_table(self):
        self.assertIsNone(answer_from_page("중도해지 이율", "정기예금", "중도해지이율\n6개월 미만\n50%"))

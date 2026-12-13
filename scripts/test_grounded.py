import unittest
from unittest.mock import patch

import grounded


class ClaimTests(unittest.TestCase):
    def test_accept_only_the_same_claim(self):
        v = "만기일 전일까지 2회 이내 가능"
        ok = "일부 인출은 만기일 전일까지 2회 이내 가능입니다."
        self.assertEqual(grounded.verified_sentence(ok, "일부 인출", v), ok)
        for replacement in ["불가", "2회 이내 가능", "만기일 이후 2회 이내 가능", "만기일 전일까지 2회 이상 가능"]:
            self.assertIsNone(grounded.verified_sentence(ok.replace(v, replacement), "일부 인출", v))

    def test_units_beneficiary_ceiling_and_proviso(self):
        for topic, source, generated in [
            ("가입대상", "실명의 개인", "법인"),
            ("가입금액", "월 10만원 이하", "연 10만원 이하"),
            ("가입금액", "최소 100원", "최대 100원"),
            ("가입기간", "1개월 이상 (단, 외화 제외)", "1개월 이상"),
            ("기본금리", "만기 연 2.1%, 월이자 연 2.0%", "만기 연 2.0%, 월이자 연 2.1%"),
            ("우대금리", "급여 이체 시 연 0.2%p", "기본금리 연 0.2%p"),
        ]:
            self.assertIsNone(grounded.verified_sentence(f"{topic}은 {generated}입니다.", topic, source))

    @patch("grounded.infer")
    def test_model_disagreement_and_exception(self, infer):
        source = dict(status="OK", citations=[{}], answer="상품\n가입대상 · 개인")
        infer.return_value = grounded.Sentence(answer="가입대상은 법인입니다.")
        self.assertEqual(grounded.realize(source, ["상품"], ["가입대상"], "누가?"), source)
        infer.side_effect = RuntimeError("offline")
        self.assertEqual(grounded.realize(source, ["상품"], ["가입대상"], "누가?")["status"], "LLM_FALLBACK")

    @patch("grounded.infer")
    def test_only_exact_product_prefix_allowed(self, infer):
        infer.return_value = grounded.Sentence(answer="정기예금 가입 기간은 ‘1개월 ~ 12개월 (월 단위)’입니다.")
        self.assertEqual(grounded.generate("정기예금", "가입기간", "1개월 ~ 12개월 (월 단위)", "기간?"),
                         infer.return_value.answer)
        self.assertIsNone(grounded.generate("정기적금", "가입기간", "1개월 ~ 12개월 (월 단위)", "기간?"))

    @patch("grounded.infer")
    def test_two_distinct_values_must_follow_visible_table_order(self, infer):
        result = dict(status="OK", citations=[{}, {}],
                      answer="|조건|가|나|\n|---|---|---|\n|가입기간|12개월|18개월 (월 단위)|")
        for sentence in ("가입기간은 각각 ‘18개월 (월 단위)’, ‘12개월’입니다.",
                         "가입기간은 각각 ‘12개월’, ‘18개월’입니다.",
                         "가입기간은 각각 ‘12개월’, ‘18개월 (월 단위)’ 이상입니다."):
            infer.return_value = grounded.Sentence(answer=sentence)
            self.assertEqual(grounded.realize(result, ["가", "나"], ["가입기간"], "얼마나?"), result)
        infer.return_value = grounded.Sentence(answer="가입 기간은 각각 ‘12개월’, ‘18개월 (월 단위)’입니다.")
        output = grounded.realize(result, ["가", "나"], ["가입기간"], "얼마나?")
        self.assertIn("가, 나 순으로 가입 기간은 각각", output["answer"])
        self.assertTrue(output["answer"].endswith(result["answer"]))

    @patch("grounded.infer")
    def test_never_describe_absent_fields_as_equal(self, infer):
        output = dict(status="INSUFFICIENT_EVIDENCE", citations=[{}],
                      answer="|조건|가|나|\n|---|---|---|\n|가입기간|12개월|공시에서 확인하지 못했어요.|")
        self.assertEqual(grounded.realize(output, ["가", "나"], ["가입기간"], "기간?"), output)
        infer.assert_not_called()

    @patch("grounded.infer")
    def test_korean_final_predicate_keeps_negation(self, infer):
        for final in ("가능", "불가"):
            infer.return_value = grounded.Sentence(answer=f"일부 인출은 {final}입니다.")
            self.assertEqual(grounded.generate("예금", "일부 인출", final, "언제?"),
                             f"예금 일부 인출은 {final}해요.")

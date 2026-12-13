import unittest
import pandas as pd

from product_scope import resolve


class ProductScopeTests(unittest.TestCase):
    def setUp(self):
        self.docs = pd.DataFrame(dict(product_name=[
            "정기예금", "별(Star) 정기예금", "경남은행 내일 ON 정기예금", "BNK달빛외화적금",
            "BNK달빛외화적금 특약", "보통예금", "제3회 희망통장", "BNK스마트 저축통장", "경남은행 스마트저축통장"
        ]))
        self.docs["title"] = self.docs.product_name + " 상품설명서 p1-1"

    def test_unique_abbreviations_before_suffix(self):
        hit = resolve("별 정기예금과 내일ON 정기예금, 6개월 비교", self.docs)
        self.assertEqual(hit.products, ("별(Star) 정기예금", "경남은행 내일 ON 정기예금"))
        self.assertEqual("".join(hit.remainder.split()), "과,6개월비교")
        self.assertEqual(resolve("달빛 외화적금 기간", self.docs).products, ("BNK달빛외화적금",))

    def test_ambiguous_fragment_and_unknown_modifier(self):
        self.assertTrue(resolve("스마트저축통장에서", self.docs).clarify)
        self.assertTrue(resolve("새상품정기예금 금리", self.docs).clarify)
        self.assertFalse(resolve("정기예금 금리", self.docs).clarify)

    def test_generic_basis_is_not_a_product_switch(self):
        self.assertFalse(resolve("보통예금 기준 금리", self.docs, ["제3회 희망통장"]).products)
        self.assertEqual(resolve("보통예금은?", self.docs, ["제3회 희망통장"]).products, ("보통예금",))

    def test_terms_do_not_mask_or_merge_with_disclosure(self):
        rows = pd.DataFrame([
            ("청춘 드림통장", "BNK경남은행 청춘 드림통장 p1-1"),
            ("청춘드림 통장", "BNK경남은행 청춘드림 통장 상품설명서 p1-1"),
            ("마을주택예금", "BNK경남은행 마을주택예금 특약 p1-1"),
            ("123.코드예금", "BNK경남은행 123.코드예금 특약 p1-1"),
        ], columns=["product_name", "title"])
        self.assertEqual(resolve("청춘드림통장", rows).products, ("청춘드림 통장",))
        self.assertEqual(resolve("마을주택예금 특약", rows).products, ("마을주택예금",))
        self.assertFalse(resolve("코드예금", rows).products)
        rows.loc[0, "title"] = "BNK경남은행 청춘 드림통장 상품설명서 p1-1"
        self.assertTrue(resolve("청춘드림통장", rows).clarify)

    def test_spoken_names_and_bounded_short_codes(self):
        rows = pd.DataFrame(dict(product_name=["오후Dream적금", "가상채권(XY)"]))
        self.assertEqual(resolve("오후 드림적금", rows).products, ("오후Dream적금",))
        self.assertEqual(resolve("XY는?", rows).products, ("가상채권(XY)",))
        self.assertFalse(resolve("XYZ는?", rows).products)
        rows.loc[2] = ["XY 전용예금"]
        self.assertTrue(resolve("XY는?", rows).clarify)

    def test_cover_extends_truncated_filename_only_with_product_type(self):
        docs = pd.DataFrame([
            ("사내전용", "BNK경남은행 사내전용 상품설명서 p1-1",
             "[상품명] 사내전용\n\n사내전용 정기예금 상품설명서\n"),
            ("사내전용 정기예금", "BNK경남은행 사내전용 정기예금 특약 p1-1", ""),
        ], columns=["product_name", "title", "content"])
        self.assertEqual(resolve("사내전용 정기예금은요?", docs).products, ("사내전용",))
        docs.loc[0, "content"] = "[상품명] 다른상품\n\n사내전용 정기예금 상품설명서"
        self.assertEqual(resolve("사내전용 정기예금은요?", docs).products, ("사내전용 정기예금",))

    def test_qualifier_is_searchable_without_turning_into_a_comparison(self):
        q = "별 정기예금 우대에 제3회 희망통장 보유도 포함돼요?"
        hit = resolve(q, self.docs)
        self.assertEqual(hit.products, ("별(Star) 정기예금",))
        self.assertIn("제3회 희망통장", hit.remainder)
        self.assertEqual(resolve("제3회 희망통장에서 별 정기예금으로 이체하려고요", self.docs).products,
                         ("별(Star) 정기예금",))
        self.assertEqual(len(resolve("별 정기예금과 제3회 희망통장 보유 조건 비교", self.docs).products), 2)

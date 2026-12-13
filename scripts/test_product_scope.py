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

"""Synthetic disclosure layouts independent of the replay corpora and the DB."""
import unittest

import pandas as pd

from clause_index import SOURCE, index

BANK = "BNK경남은행"
PRODUCT = "가상저축"


def sheet(body, number=1, part=1, version="a", kind=" 상품설명서"):
    title = PRODUCT + kind
    return dict(id=100 * number + part, institution=BANK, product_name=PRODUCT, source=SOURCE,
                category="예금", title=f"{BANK} {title} p{number}-{part}",
                content=f"[출처파일] {title}.pdf\n[SHA256] {version * 64}\n"
                        f"[상품명] {PRODUCT}\n[페이지] {number}\n\n{body}")


def catalog(*pages):
    return index(BANK, pd.DataFrame(pages))


def rows(*bodies):
    return catalog(*(sheet(text, i) for i, text in enumerate(bodies, 1)))[PRODUCT]


class SourceTests(unittest.TestCase):
    def test_title_filename_and_envelope_must_agree(self):
        for field, old, new in [
            ("title", PRODUCT, "다른저축"),
            ("title", BANK, "BNK부산은행"),
            ("content", "상품설명서.pdf", "특약.pdf"),
            ("content", "[페이지] 1", "[페이지] 1\n[페이지] 2"),
        ]:
            with self.subTest(field=field, new=new):
                row = sheet("가입대상\n개인")
                row[field] = row[field].replace(old, new)
                self.assertFalse(catalog(row))

    def test_cover_and_document_kind_apply_to_all_pages(self):
        terms = sheet("페이지 1/2\n가상저축 특약\n제1조", kind="")
        self.assertFalse(catalog(terms, sheet("가입금액\n7만원", 2, kind="")))
        main = sheet("가상저축 상품설명서\n이 계약에는 특약이 적용됩니다.\n가입금액\n3만원")
        other = sheet("가입금액\n7만원", kind=" 특약", version="b")
        self.assertEqual(catalog(main, other)[PRODUCT]["가입금액"].value, "3만원")
        self.assertFalse(catalog(main, sheet("가입금액\n7만원", version="b")))

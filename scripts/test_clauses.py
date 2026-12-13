import unittest

import pandas as pd

from clause_index import SOURCE, index

K, B = "BNK경남은행", "BNK부산은행"


def page(body, number=1, name="정기예금", bank=K, part=1, version="a", source=SOURCE):
    return dict(id=number * 100 + part, product_name=name, institution=bank, category="예금", source=source,
                title=f"{bank} {name} 상품설명서 p{number}-{part}",
                content=f"[출처파일] {name}.pdf\n[SHA256] {version*64}\n[상품명] {name}\n[페이지] {number}\n\n{body}")


class IndexTests(unittest.TestCase):
    def test_versions_and_scopes(self):
        body = "가입대상\n개인"
        rows = [page(body), page(body, bank=B), page(body, name="다른상품"), page(body, source="이전 버전")]
        hit = index(K, pd.DataFrame(rows), ["정기예금"])
        self.assertEqual(list(hit), ["정기예금"])
        self.assertEqual(hit["정기예금"]["가입대상"].spans[0].row.institution, K)
        rows.append(page(body, version="b"))
        self.assertNotIn("정기예금", index(K, pd.DataFrame(rows)))

    def test_repeated_table_headers_and_following_page(self):
        first = "계약기간\n6개월 이상\n기본이율\n(연%, 세전)\n계약기간\n기본이율\n6개월 이상\n연 1.25%"
        second = "4 - 2\n※ 12개월은 제외\n우대이율\n만기시만 연 0.2%p"
        rows = index(K, pd.DataFrame([page(second, 2), page(first)]))["정기예금"]
        self.assertEqual(rows["가입기간"].value, "6개월 이상")
        rate = rows["기본금리"]
        self.assertEqual([s.row.id for s in rate.spans], [101, 201])
        self.assertIn("연%, 세전", rate.value)
        self.assertIn("제외", rate.value)
        self.assertNotIn("우대", rate.value)
        gap = index(K, pd.DataFrame([page(first), page(second, 3)]))
        self.assertNotIn("제외", gap["정기예금"]["기본금리"].value)

    def test_overlap_and_contiguous_snippets(self):
        value = "".join(f"{i}번째 조건\n" for i in range(60)) + "단, 만기 전은 제외"
        body = "가입대상\n" + value + "\n가입금액\n100원"
        docs = pd.DataFrame([page(body[:260]), page(body[80:], part=2)])
        row = index(K, docs)["정기예금"]["가입대상"]
        self.assertEqual(row.value, value)
        self.assertEqual(len(row.spans), 2)
        for span in row.spans:
            self.assertIn(span.text, span.row.content)
            self.assertEqual(span.citation()["title"], span.row.title)

    def test_conflicting_rows_cannot_be_selected(self):
        docs = pd.DataFrame([page("분할해지\n불가"), page("분할해지\n가능", 2)])
        self.assertNotIn("일부 인출", index(K, docs)["정기예금"])

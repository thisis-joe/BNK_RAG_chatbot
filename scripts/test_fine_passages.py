import unittest

import pandas as pd

import fine_passages
from clause_index import Clause, SOURCE, key

BANK, OTHER = "BNK부산은행", "BNK경남은행"
NAME = "가상 적금"


def page(body, number=1, part=1, bank=BANK, name=NAME, version="a", source=SOURCE):
    return dict(id=number * 100 + part, product_name=name, institution=bank, category="적금",
                source=source, title=f"{bank} {name} 상품설명서 p{number}-{part}",
                content=f"[출처파일] {name}.pdf\n[SHA256] {version * 64}\n[상품명] {name}\n"
                        f"[페이지] {number}\n\n{body}")


class PassageTests(unittest.TestCase):
    def passages(self, *rows):
        pages = fine_passages._pages(BANK, pd.DataFrame(rows), NAME)
        hits = list(fine_passages._passages(pages or []))
        for hit in hits:
            self.assertIsInstance(hit, Clause)
            self.assertEqual(hit.product, NAME)
            self.assertLessEqual(len(hit.value), 330)
            self.assertEqual(key(hit.value), key("".join(s.text for s in hit.spans)))
            for span in hit.spans:
                self.assertEqual(span.row.institution, BANK)
                self.assertIn(span.text, span.row.content.split("\n\n", 1)[1])
        return hits

    def test_scope_version_and_metadata(self):
        body = "판매기간\n8월부터 10월까지"
        other = "판매기간\n9월부터 11월까지"
        terms = page(other)
        terms["title"] = "특약 p1-1"
        hits = self.passages(page(body), page(other, bank=OTHER), page(other, name="다른 적금"),
                             page(other, source="과거 공시"), terms)
        self.assertEqual([hit.value for hit in hits], ["판매기간 8월부터 10월까지"])
        self.assertFalse(self.passages(page(body), page(other, number=2, version="b")))
        wrong = page(body)
        wrong["content"] = wrong["content"].replace("[상품명] ", "[상품명] 다른 ")
        self.assertFalse(self.passages(wrong))

    def test_overlap_then_following_page_exception(self):
        body = "특별 중도\n해지\n" + " ".join(f"{i}번째 증빙서류" for i in range(28))
        note = "※ 단, 해외 발급 서류는 제외합니다."
        hits = self.passages(page(body[45:], part=2), page(body[:225]),
                             page("페이지 2 / 3\n" + note + "\n가입금액\n월 1만원", 2))
        self.assertEqual([s.row.id for s in hits[0].spans], [101, 102, 201])
        self.assertEqual(hits[0].value, " ".join(body.split()) + " " + note)
        self.assertFalse(self.passages(page(body[:225]), page(body[45:], part=3)))
        self.assertFalse(self.passages(page(body), page(note, 3)))

    def test_no_truncated_or_detached_exception(self):
        for tail in ("(단, 신청 시", "단,", "다만", "※", "단, " + "첨부 자료 " * 70):
            with self.subTest(tail=tail):
                self.assertFalse(self.passages(page("판매기간\n9월 말까지\n" + tail)))

    def test_sales_limit_belongs_with_period(self):
        hits = self.passages(page("판매 기간 ▣ 5월부터 9월까지\n판매한도\n100좌\n"
                                  "※ 소진시 조기 종료\n가입기간\n12개월"))
        self.assertEqual(hits[0].value, "판매 기간 ▣ 5월부터 9월까지 판매한도 100좌 ※ 소진시 조기 종료")

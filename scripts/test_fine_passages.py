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


class LookupTests(unittest.TestCase):
    def find(self, question, body, *more):
        docs = pd.DataFrame([page(body), *more])
        hits = fine_passages.find(BANK, docs, NAME, question)
        self.assertLessEqual(len(hits), 5)
        for hit in hits:
            self.assertEqual(key(hit.value), key("".join(span.text for span in hit.spans)))
            self.assertEqual(hit.value, " ".join(hit.value.split()))
            self.assertLessEqual(len(hit.value), 330)
        return hits

    def test_eligibility_and_exclusions_stay_together(self):
        text = ("우대금리\n① 다자녀 가구인 경우 연 0.4%p\n"
                "※ 단, 신규 가입 때 가족관계증명서 제출 필수\n"
                "② 장기 거래 고객 연 0.2%p\n최고금리\n연 3.4%")
        hit = self.find("가상적금 다자녀 우대 이율은 얼마예요?", text)[0]
        self.assertIn("연 0.4%p", hit.value)
        self.assertIn("가족관계증명서 제출 필수", hit.value)
        self.assertNotIn("3.4%", hit.value)
        self.assertFalse(self.find("대학생 우대 금리는 얼마인가요?", text))

    def test_numbered_event_in_long_table(self):
        row = ("② 자전거 출근 인증 우대이율 연 0.30%p\n"
               "※ 출근 인증은 월 4회까지 인정, 우천 시 제외\n"
               "※ 단, 가입한 달에는 2회만 인정")
        text = ("이벤트 우대이율\n① 독서 우대이율\n" + "독서 인증 기준 " * 25 +
                "\n" + row + "\n③ 걷기 우대이율\n" + "누적 걸음 수 " * 30)
        hit = self.find("자전거 출근 인증 몇 번까지 되나요?", text)[0]
        self.assertEqual(hit.value, " ".join(row.split()))
        self.assertFalse(self.find("자전거 출근 인증 경품 배송은?", text))

    def test_special_termination(self):
        text = ("특별중도해지\n- 조건 : 4개월 경과 계좌에 한함\n"
                "- 사유 : 해외 유학, 출산\n- 증빙 서류 : 입학허가서, 출생증명서\n"
                "※ 중복 신청 불가\n중도해지이율\n연 0.1%")
        hit = self.find("해외유학으로 특별해지하려면 어떤 서류가 필요해요?", text)[0]
        self.assertIn("4개월 경과", hit.value)
        self.assertIn("입학허가서", hit.value)
        self.assertIn("중복 신청 불가", hit.value)
        self.assertNotIn("0.1%", hit.value)
        self.assertFalse(self.find("분양당첨 특별해지 증빙 서류가 뭔가요?", text))

    def test_unsupported_requests(self):
        text = "이벤트\n영수증 등록시 포인트 제공\n판매기간\n7월 1일 ~ 9월 30일"
        for q in ("", NAME, "가상 적금 조건 알려줘", "오늘 날씨는?", "영수증 등록 몇 번?", "이벤트 언제 시작해요?",
                  "동물병원 이벤트 있어요?", "영수증 대출은?", "영수증 등록 수수료는?", "영수증 등록 금리는?"):
            with self.subTest(q=q):
                self.assertFalse(self.find(q, text))

    def test_conflicting_or_incomplete_answer(self):
        self.assertFalse(self.find("판매 기간은?", "판매기간\n1월 1일부터 9월 30일까지",
                                   page("판매기간\n2월 1일부터 8월 31일까지", 2)))
        self.assertFalse(self.find("판매 기간은?", "판매기간\n9월 30일까지\n(단, 한도 소진"))
        self.assertFalse(self.find("쿠폰 발급 횟수?", "이벤트\n쿠폰 발급을 위해서는 다음과 같은"))

    def test_no_cross_product_or_cross_bank_fill(self):
        text = "이벤트\n도서관 방문 인증은 4회까지 가능"
        docs = pd.DataFrame([page(text, bank=OTHER), page(text, name="비슷한 적금"),
                             page(text, source="과거 공시")])
        for bank, name in [(BANK, NAME), (BANK, ""), ("", NAME)]:
            self.assertFalse(fine_passages.find(bank, docs, name, "도서관 방문 몇 회?"))

    def test_compounds_and_word_edges(self):
        text = ("세제혜택\n특별법에 의한 감면 혜택을 제공합니다.\n"
                "재예치\n판매일 기준 기존 계약기간과 동일한 기간으로 가능\n"
                "특별중도해지\n납입원금을 기준으로 산정합니다.")
        self.assertFalse(self.find("판매 기간은 언제까지?", text))
        self.assertFalse(self.find("입원으로 특별 해지 가능해요?", text))
        self.assertFalse(self.find("입원 가능해요?", text))
        self.assertFalse(self.find("특별 해지 가능해요?", text.split("특별중도해지")[0]))

    def test_preserve_bulleted_exceptions_and_first_entry_preamble(self):
        text = ("우대이율\n☞ 중도해지 시 우대이율 적용 불가\n"
                "① 기부 인증 시 연 0.4%p\n▣ 단, 익명 기부는 제외합니다.\n"
                "② 독서 인증 시 연 0.2%p\n" + "지정 서점에서 구매 " * 40)
        hit = self.find("기부 인증 우대금리 조건은?", text)[0]
        self.assertIn("익명 기부는 제외", hit.value)
        self.assertIn("중도해지 시", hit.value)
        self.assertNotIn("독서", hit.value)

    def test_ranked_list_is_bounded_and_deduplicated(self):
        text = "\n".join(f"{label}\n▣ 산책 참여는 월 5회까지 가능합니다." for label in
                         ("산책기간", "건강관리", "건강관리", "참가자격", "경품신청", "참여방법", "순위산정"))
        hits = self.find("산책 참여 횟수는?", text)
        self.assertEqual(len(hits), 5)
        self.assertEqual(hits[0].label, "산책기간")
        self.assertEqual(len({hit.value for hit in hits}), len(hits))

    def test_deadline_and_early_close(self):
        text = "판매기간\n2027.03.01 ~ 2027.04.30\n※ 단, 한도 소진 시 조기 종료\n계약기간\n1년"
        hit = self.find("가상 적금 판매 기간은 언제까지예요?", text)[0]
        self.assertEqual(hit.value, "판매기간 2027.03.01 ~ 2027.04.30 ※ 단, 한도 소진 시 조기 종료")


if __name__ == "__main__":
    unittest.main()

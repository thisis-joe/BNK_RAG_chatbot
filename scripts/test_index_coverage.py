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


class FieldTests(unittest.TestCase):
    def test_product_cells_and_restrictions_stay_separate(self):
        fields = rows("상품유형 ▣ 거치식\n거래방법\n▣ 신규 : 창구\n"
                      "거래방식\n연계 거래\n※ 잔액 필요\n이자계산\n방법\n평균잔액 기준\n"
                      "적용세율\n별도 공시\n한도대출모계좌 가능\n예금담보대출 불 가\n"
                      "양도 및\n질권설정\n동의 필요\n무통장거래\n발행 불가\n"
                      "계약의 신규\n창구\n계약의 해지\n영업점")
        self.assertEqual(fields["상품유형"].value, "▣ 거치식")
        self.assertEqual(fields["거래방식"].value, "연계 거래\n※ 잔액 필요")
        self.assertEqual(fields["이자계산"].value, "평균잔액 기준")
        self.assertEqual(fields["한도대출모계좌"].value, "가능")
        self.assertEqual(fields["예금담보대출"].value, "불 가")
        self.assertEqual(fields["양도"].value, "동의 필요")
        self.assertEqual(fields["무통장거래"].value, "발행 불가")
        self.assertEqual(fields["해지방법"].value, "영업점")
        self.assertNotIn("가입방법", fields)  # conflicting opening channels

    def test_limits_and_footnotes_are_local_to_the_cell(self):
        fields = rows("개설보증금\n없음\n교부대상 권종\n수표\n교부가능량\n한 권 주)\n"
                      "주) 남은 수표가 없을 때만\n거래중지계좌\n편입 및 해제\n요청 시 해제\n"
                      "※ 편입조건\n- 잔액 기준\n계약의 해지\n방문 필요")
        self.assertEqual(fields["개설보증금"].value, "없음")
        self.assertEqual(fields["교부가능량"].value, "한 권 주)\n주) 남은 수표가 없을 때만")
        self.assertEqual(fields["거래중지계좌"].value, "요청 시 해제\n※ 편입조건\n- 잔액 기준")
        self.assertNotIn("해지", fields["거래중지계좌"].spans[0].text)

    def test_peer_bullets_and_parallel_values(self):
        fields = rows("▶ 전환가입: 불가\n▶ 단, 기존 회원 제외\n▶ 문의는 지점으로\n"
                      "\uf071 잔액증명서 : 발급 가능\n\uf071 담보취득 : 불가")
        self.assertEqual(fields["전환가입"].value, "불가\n▶ 단, 기존 회원 제외")
        self.assertEqual(fields["잔액증명서"].value, "발급 가능")
        self.assertNotIn("잔액증명서", rows("잔액증명서\n가능\n불가"))

    def test_channel_and_feature_are_bounded(self):
        fields = rows("\uf071 상품특징\n가. 자유 적립\n2. 거래 조건\n무통장거래\n선택 가능\n"
                      "가입가능 채널 영업점, 모바일\n계약의 해지\n창구")
        self.assertEqual(fields["가입방법"].value, "영업점, 모바일")
        self.assertEqual(fields["상품특징"].value, "가. 자유 적립")

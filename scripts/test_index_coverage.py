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


class TableTests(unittest.TestCase):
    conditions = "수수료\n우대서비스\n■ 제공조건\n① 자동납부 3건 주1)\n(주1) 해지 건은 제외"
    benefits = "수수료 우대서비스\n■ 수수료 우대서비스\n면제항목\n면제횟수\n이체\n월 7회"
    duration = "수수료 우대서비스\n■ 수수료 면제기간\n구분\n면제기간\n신규가입\n한 달\n전환가입\n두 달"

    def test_criteria_benefits_and_period_share_notes_but_keep_offsets(self):
        for blocks in [(self.conditions, self.benefits, self.duration),
                       (self.conditions + "\n구 분\n내 용\n" + self.benefits, self.duration)]:
            fields = rows(*blocks, "□ 제공기간\n다음달부터\n이자계산방법\n단리")
            fee = fields["수수료"]
            self.assertIn("해지 건은 제외", fee.value)
            self.assertIn("월 7회", fee.value)
            self.assertIn("전환가입\n두 달", fee.value)
            self.assertIn("다음달부터", fee.value)
            self.assertNotIn("전환가입", fields)
            self.assertNotIn("단리", fee.value)
            for s in fee.spans:
                self.assertEqual(s.text, s.row.content[s.start:s.end])
                self.assertNotIn("이자계산", s.text)

    def test_repeated_criteria_or_intervening_field_cannot_be_merged(self):
        conflict = self.conditions.replace("3건", "9건")
        for blocks in [(self.conditions, conflict), (self.conditions + "\n" + conflict,),
                       (self.conditions + "\n적용세율\n일반\n" + self.benefits,)]:
            self.assertNotIn("수수료", rows(*blocks))
        gap = catalog(sheet(self.conditions), sheet(self.benefits, 3))[PRODUCT]
        self.assertNotIn("수수료", gap)

    def test_independent_special_service_does_not_expand_general_fees(self):
        fields = rows(self.conditions + "\n" + self.benefits + "\n■ 특별 수수료 우대서비스\n(1) 최초 가입",
                      "2/3\n(2) 추가 혜택\n※ 한 번만\n계약의 해지\n방문")
        self.assertNotIn("최초 가입", fields["수수료"].value)
        self.assertTrue(all(s.row.id == 101 for s in fields["수수료"].spans))
        self.assertEqual(fields["특별수수료우대"].value, "(1) 최초 가입\n(2) 추가 혜택\n※ 한 번만")

    def test_group_heading_is_not_a_standalone_citation(self):
        fields = rows("지원금\n구분\n내용\n지원금\n이란?\n장려금\n지급시기\n익월\n※ 예외\n5\n유의사항")
        self.assertEqual(len(fields["지원금"].spans), 1)
        self.assertTrue(fields["지원금"].spans[0].text.endswith("※ 예외"))

    def test_split_example_and_common_rate_exception(self):
        fields = rows("우대이율\n납부 이력이 있으\n1\n거래조건",
                      "면 연 0.4% 적용\n※ 해지 시 우대이율 제외\n최고이율\n연 3%")
        rate = fields["우대금리"]
        self.assertEqual(len(rate.spans), 2)
        self.assertIn("해지 시 우대이율 제외", rate.value)
        self.assertNotIn("최고이율", rate.spans[1].text)
        self.assertEqual(len(rows("우대이율\n연 1%", "다른 안내\n※ 우대 없음")["우대금리"].spans), 1)

    def test_worked_example_needs_resuming_enumeration(self):
        first = "이자지급\n만기\n전환신규\n가. 종전 기록은 유지"
        second = "2/2\n됩니다.\n[예시]\n회차 인정\n나. 전환일 변경\n소득공제\n별도 신청"
        fields = rows(first, second)
        self.assertEqual(fields["이자지급"].value, "만기")
        self.assertTrue(fields["전환신규"].value.endswith("나. 전환일 변경"))
        self.assertNotIn("인정", rows(first, second.replace("나.", "다."))["전환신규"].value)

    def test_overlap_seam_preserves_numbered_note_without_repetition(self):
        body = "입금제한\n" + "".join(f"{i}월 입금 조건\n" for i in range(1, 13))
        body += "※ 공통 제한\n" + "추가 설명 문구 " * 18 + "\n3. 초과금은 반드시 별도 계좌로 수령합니다."
        end = body.index("별도")
        row = catalog(sheet(body[:end]), sheet(body[end-180:], part=2))[PRODUCT]["입금제한"]
        self.assertEqual("".join(s.text for s in row.spans), body)
        self.assertIn("초과금은 반드시 별도 계좌", row.spans[-1].text)

    def test_risk_grade_stops_before_general_scale(self):
        fields = rows("원금 비보장\n손실 위험\n수수료 및 보수\n없음\n판매사\n부여\n위험등급\n"
                      "4등급\n투자위험\n등급의미\n1등급 ~ 6등급")
        self.assertEqual(fields["원금비보장"].value, "손실 위험")
        self.assertEqual(fields["위험등급"].value, "4등급")

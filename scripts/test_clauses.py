import unittest

import pandas as pd

from clause_index import SOURCE, index
from clause_terms import amount_fits
from clauses import answer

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

    def test_same_ids_changed_content_and_mutable_view(self):
        docs = pd.DataFrame([page("가입대상\n개인")])
        index(K, docs)["정기예금"].clear()
        self.assertIn("가입대상", index(K, docs)["정기예금"])
        docs.loc[0, "content"] = docs.loc[0, "content"].replace("개인", "법인")
        self.assertEqual(index(K, docs)["정기예금"]["가입대상"].value, "법인")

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

    def test_unrelated_page_is_not_a_rate_note(self):
        first = page("기본금리\n연 2.1%")
        second = page("페이지 2/4\n이벤트\n우대금리\n등록시 0.2%p", 2)
        rate = index(K, pd.DataFrame([first, second]))["정기예금"]["기본금리"]
        self.assertEqual(rate.value, "연 2.1%")
        self.assertEqual(len(rate.spans), 1)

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


class AnswerTests(unittest.TestCase):
    def ask(self, docs, topics, products=("정기예금",), **slots):
        out = answer(K, pd.DataFrame(docs), list(products), topics, slots, "아무 표현")
        if out:
            for c in out["citations"]:
                self.assertTrue(any(r["institution"] == K and r["id"] == c["documentId"]
                                    and r["product_name"] == c["productName"]
                                    and r["title"] == c["title"] and c["snippet"] in r["content"] for r in docs))
        return out

    def test_compound_partial_order_and_bank(self):
        a = page("가입대상\n제한없음\n가입금액\n최소 100원 이상\n분할해지\n만기일 전일까지 2회 이내 가능")
        b = page("가입대상\n개인\n분할인출\n불 가", name="정기적금")
        docs = [a, b, page("가입금액\n500원", name="정기적금", bank=B)]
        result = self.ask(docs, ["일부 인출", "가입금액"], ["정기적금", "정기예금"])
        self.assertEqual(result["status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(result["products"], ["정기적금", "정기예금"])
        self.assertIn("정기적금 · 불가", result["answer"])
        self.assertIn("정기예금 · 만기일 전일까지 2회 이내 가능", result["answer"])
        self.assertIn("정기적금 · 공시에서 확인하지 못했어요", result["answer"])
        self.assertNotIn("500원", result["answer"])
        self.assertEqual(len(result["citations"]), 3)
        self.assertIsNone(self.ask(docs, ["가입대상"], []))
        self.assertIsNone(self.ask(docs, []))
        self.assertEqual(self.ask([a], ["가입대상", "서류"])["status"], "INSUFFICIENT_EVIDENCE")

    def test_holiday_keeps_exception_and_new_account_separate(self):
        body = ("거래방법\n▣ 신규 : 영업점\n▣ 해지 : 모바일뱅킹\n계약의 해지\n"
                "▣ 계좌의 만기가 휴일인 경우 만기해지로 적용\n(단, 계약기간 1개월은 중도해지로 적용)\n휴면예금 및")
        out = self.ask([page(body)], ["가입방법", "휴일 만기"])
        self.assertEqual(out["status"], "OK")
        self.assertIn("1개월은 중도해지", out["answer"])
        self.assertNotIn("휴면", out["answer"])
        self.assertNotIn("모바일", out["answer"])

    def test_rate_columns_notes_and_missing_term(self):
        body = ("가입기간\n1개월 이상 5년 이내\n기본이율\n(연%, 세전)\n계약기간\n만기지급식\n월이자지급식\n"
                "1개월 이상\n2.10\n2.00\n12개월 이상\n2.50\n2.40\n※ 3년 초과 시 재산정\n우대금리\n급여 이체 시 연 0.2%p")
        out = self.ask([page(body)], ["기본금리", "우대금리"], months=12)
        self.assertIn("만기 연 2.50%, 월이자 연 2.40%", out["answer"])
        self.assertIn("3년 초과 시 재산정", out["answer"])
        self.assertIn("급여 이체 시 연 0.2%p", out["answer"])
        self.assertEqual(out["status"], "OK")
        self.assertNotIn("2.50", self.ask([page(body)], ["기본금리"], months=61)["answer"])
        self.assertEqual(self.ask([page(body)], ["기본금리"])["answer"].count("?"), 1)
        broken = body.replace("\n2.40", "")
        self.assertEqual(self.ask([page(broken)], ["기본금리"], months=12)["status"], "INSUFFICIENT_EVIDENCE")

    def test_transposed_table_and_contradictory_minimum(self):
        body = ("▶ 상품특징 : 매월 적립하여 6개월 이상 5년 이내에서 만기 선택\n가입기간\n1개월 이상, 5년 이내\n"
                "기본이율\n(연%, 세전)\n계약기간\n1개월 이상 ~\n6개월 미만\n6개월 이상 ~\n1년 미만\n연이율\n1.65%\n2.15%")
        docs = [page(body)]
        out = self.ask(docs, ["기본금리"], months=3)
        self.assertNotIn("1.65%", out["answer"])
        self.assertEqual(out["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("6개월 이상", out["answer"])
        self.assertEqual(len(out["citations"]), 2)
        self.assertIn("2.15%", self.ask(docs, ["기본금리"], months=6)["answer"])

    def test_limits(self):
        self.assertFalse(amount_fits("월 100원 이상 (총 적립한도는 최고 1억원)", 10000000, 12))
        self.assertTrue(amount_fits("최소 1천원 이상 (최고 가입금액 제한없음)", 1000, 6))
        self.assertFalse(amount_fits("월 1만원 이상 50만원 이하 (만원 단위)", 10500, 6))
        self.assertFalse(amount_fits("일 1천원 ~ 10만원 이하", 3000, 6))
        self.assertTrue(amount_fits("고객당 1백만원 ~ 5억원 이하", 1000000, 6))

    def test_explore_never_pads_and_ignores_ambiguous_age(self):
        body = "가입대상\n개인\n가입금액\n월 1만원 이상 50만원 이하 (만원 단위)\n계약기간\n6개월, 12개월"
        docs = [page(body, name="자유적금"), page(body.replace("개인", "만 18세 이하 실명의 개인"), name="학생적금"),
                page(body, name="정기예금"), page(body, name="타행적금", bank=B)]
        out = self.ask(docs, [], [], monthly=200000, months=6, age="10대", compare=True)
        self.assertEqual(out["products"], ["자유적금"])
        self.assertIn("하나", out["answer"])
        self.assertEqual(len(self.ask(docs, [], [], monthly=200000, months=6, age="만 17세", explore=True)["products"]), 2)
        for slots in [dict(monthly=2000), dict(monthly=200000, months=7), dict(lump=1, monthly=200000)]:
            self.assertFalse(self.ask(docs, [], [], explore=True, **slots)["products"])

    def test_conditional_rate_does_not_imply_guaranteed_interest(self):
        body = ("우대이율\n우대이율은 만기해지 시 제공되며, 중도해지 시에는 제공하지 않습니다.\n"
                + "쿠폰 등록 조건 " * 22 + "\n최고 우대이율\n0.50%\n최고이율\n연 3.00%")
        out = self.ask([page(body)], ["우대금리"])
        self.assertIn("0.50%", out["answer"])
        self.assertIn("중도해지 시에는 제공되지", out["answer"])
        self.assertNotIn("3.00%", out["answer"])
        self.assertIn("쿠폰", out["citations"][0]["snippet"])
        self.assertEqual(out["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("개별 항목", out["answer"])

    def test_ambiguous_cells_and_truncated_exceptions(self):
        docs = [page("계약기간\n1개월~36개월\n기본이율\n(연%, 세전)\n"
                     "1개월 이상 18개월 미만\n2.30\n12개월 이상 36개월 이하\n2.50")]
        self.assertFalse(self.ask(docs, ["기본금리"], months=12)["citations"])
        for body in ("분할인출\n불 가\n이 상품은 인출 가능합니다.", "분할해지\n가능 (단, 6개월"):
            self.assertFalse(self.ask([page(body)], ["일부 인출"])["citations"])
        self.assertFalse(amount_fits("월 1만원 이상 (가입기간 내 저축횟수 5회 이내, 만기일 전일까지 입금 가능)", 10000, 6))

    def test_restriction_overrides_unqualified_no_limit(self):
        doc = page("가입대상\n개인\n가입좌수\n제한없음\n비대면 개설\n및 해지 제한\n"
                   "■ 대상\n신규 고객\n■ 비대면 개설 제한\n당일에는 추가 개설 불가. 영업점 가능.\n"
                   "■ 비대면 해지 제한\n모바일 해지 불가.\n유의사항")
        result = self.ask([doc], ["가입제한"])
        self.assertNotIn("제한없음", result["answer"])
        self.assertIn("신규 고객", result["answer"])
        self.assertIn("추가 개설 불가", result["answer"])
        self.assertIn("영업점 가능", result["answer"])
        self.assertTrue(any("모바일 해지 불가" in c["snippet"] for c in result["citations"]))
        self.assertNotEqual(result["status"], "OK")

    def test_account_frequency_in_eligibility_row(self):
        doc = page("가입대상\n개인 (1일 1계좌)\n가입금액\n1만원 ~ 10만원")
        result = self.ask([doc], ["가입제한"])
        self.assertIn("1일 1계좌", result["answer"])
        self.assertTrue(result["citations"])

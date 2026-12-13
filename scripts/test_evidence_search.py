import unittest
import pandas as pd

from clause_index import SOURCE, key
from evidence_search import search, related, requests_terms

BANK = "BNK경남은행"
NAME = "희망예금"


def page(body, product=NAME, number=1, kind="특약", version="a", bank=BANK):
    title = f"{product} {kind}"
    return dict(id=number + (100 if kind == "상품설명서" else 0), institution=bank, source=SOURCE, category="예금",
                product_name=product, title=f"{bank} {title} p{number}-1",
                content=f"[출처파일] {title}.pdf\n[SHA256] {version * 64}\n[상품명] {product}\n"
                        f"[페이지] {number}\n\n{body}")


class RetrievalTests(unittest.TestCase):
    def test_complete_article_and_page_exception(self):
        first = page("제 1조 거래조건\n미술관 방문 인증은 가능합니다.")
        last = page("단, 휴관일은 제외합니다.\n제 2조 중도해지\n불가\n부 칙\n시행일", number=2)
        q = "특약에서 미술관 방문 인증은요?"
        r = related(search(BANK, pd.DataFrame([first, last]), q, [NAME]), NAME, q)
        self.assertEqual(len(r.spans), 2)
        self.assertIn("휴관일은 제외", r.value)
        self.assertNotIn("중도해지", r.value)
        self.assertEqual(key(r.value), key("".join(s.text for s in r.spans)))

    def test_one_version_and_bank(self):
        body = "제 1조 혜택\n미술관 방문 인증이 필요합니다."
        q = "미술관 방문 인증"
        for rows in [[page(body), page(body, version="b")], [page(body, bank="BNK부산은행")],
                     [page(body, number=2)], [page(body), page(body, number=3)]]:
            self.assertFalse(search(BANK, pd.DataFrame(rows), q, [NAME]))
        hits = search(BANK, pd.DataFrame([page(body, product="달빛예금")]), q, [NAME])
        self.assertTrue(hits)
        self.assertIsNone(related(hits, NAME, q))

    def test_two_disclosures_and_requested_source(self):
        body = "제 1조 혜택\n미술관 방문 인증을 신청합니다."
        docs = pd.DataFrame([page(body), page("우대금리\n미술관 방문 인증 필수", kind="상품설명서")])
        for question, kind in [("미술관 방문 인증", "상품설명서"), ("미술관 방문 인증 특약", "특약")]:
            hit = related(search(BANK, docs, question, [NAME]), NAME, question)
            self.assertIn(kind, hit.spans[0].row.title)
        docs.loc[0, "content"] = docs.loc[0, "content"].replace("미술관", "건축전")
        self.assertFalse(search(BANK, docs, "문화재 관람", [NAME]))
        hits = search(BANK, docs, "미술관", [NAME])
        self.assertEqual(len(hits), 1)
        self.assertIsNone(related(hits, NAME, "미술관 방문 며칠?"))
        self.assertIsNone(related(hits, NAME, "미술관 방문 몇 번?"))

    def test_no_detached_limit_or_false_positive(self):
        body = "제 1조 혜택\n미술관 방문 인증을 신청합니다.\n단, " + "예약한 경우 " * 100 + "에만 가능합니다."
        self.assertFalse(search(BANK, pd.DataFrame([page(body)]), "미술관 방문", [NAME]))
        self.assertFalse(search(BANK, pd.DataFrame([page("제 1조 혜택\n납입원금은 환급합니다.")]), "입원", [NAME]))

    def test_terms_as_a_feature_not_a_source(self):
        self.assertFalse(requests_terms("자동 연장 특약 신청은 언제 해요?"))
        self.assertTrue(requests_terms("약관에 따르면 어떤가요?"))
        self.assertTrue(requests_terms("특약 기준 몇 회인가요?"))

    def test_explicit_supplement_and_followup_source(self):
        import consultation
        import intake
        from dialog_state import Consultation
        from unittest.mock import Mock
        state = Consultation(BANK, turn=1)
        fallback = Mock(side_effect=AssertionError("must not use generic disclosure"))
        docs = pd.DataFrame([page("제 1조 혜택\n미술관 방문 인증을 신청합니다."),
                             page("가입기간\n1년", kind="상품설명서")])
        r = consultation.respond(state, NAME + " 특약의 미술관 방문 인증은?", docs, fallback, fallback)
        self.assertEqual(r["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("특약 1쪽", intake.recall(state, "source")["answer"])
        r = consultation.respond(state, NAME + " 특약상 가입기간이 몇 년?", docs, fallback, fallback)
        self.assertFalse(r["citations"])

    def test_feature_discovery_preserves_the_product_across_turns(self):
        import consultation
        import clauses
        from dialog_state import Consultation
        from unittest.mock import Mock
        state = Consultation(BANK)
        def example(name, benefit):
            return page(f"상품특징\n{benefit} 참여 고객을 위한 적금\n가입기간\n12개월", product=name, kind="상품설명서")
        docs = pd.DataFrame([example("초록적금", "나무심기"), dict(example("파랑적금", "바다청소"), id=2)])
        def ask(question):
            state.turn += 1
            return consultation.respond(state, question, docs, Mock(return_value=None), clauses.answer)
        self.assertIn("초록적금", ask("나무심기 관련 적금 있어요?")["answer"])
        self.assertEqual(state.get("active"), "초록적금")
        self.assertIn("12개월", ask("가입기간은?")["answer"])
        state.set("candidates", ["초록적금", "파랑적금"])
        r = ask("바다청소 쪽의 가입기간은?")
        self.assertEqual({c["productName"] for c in r["citations"]}, {"파랑적금"})

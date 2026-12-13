from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
import app
import consultation

K = "BNK경남은행"
B = "BNK부산은행"


def pages(bank):
    body = ("▶ 상품특징 : 여유자금을 일정기간 예치하는 상품\n가입대상\n제한없음\n가입기간\n1개월 이상 5년 이내\n"
            "분할해지\n" + ("만기일 전일까지 2회 이내 가능" if bank == K else "불가") + "\n계약의 해지")
    return pd.DataFrame([dict(id=i, title=n + " 상품설명서 p1-1", product_name=n, institution=bank, content=body,
                              source=app.LIVE_SOURCE, category="예금") for i, n in enumerate(("정기예금", "정기적금"), 1)])


class ConsultationTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", RAG_GENERATION_MODE="local", RAG_DIALOG_VERSION="08",
                                     RAG_REALIZE="0"))
        self.fetch = self.enterContext(patch.object(app, "fetch_documents", side_effect=pages))
        self.key = str(uuid4())

    def ask(self, text, bank=K, history=()):
        return app.ask(app.AskRequest(bank=bank, question=text, sessionId=self.key, history=history))

    def test_input_help_does_not_open_the_catalog(self):
        for q in ("받아쓰기로 입력했는데 오타가 나면?", "상품 이름 없을 때 뭘 알려 주면 돼요?"):
            self.assertEqual(self.ask(q).status, "DIRECT")
        self.fetch.assert_not_called()
        self.assertTrue(self.ask("오타였어요. 정기예금 가입기간을 알려줘").citations)
        with patch.object(consultation, "classify", return_value=[]):
            self.assertNotEqual(self.ask("그 다음에 바꾸는 건요?").status, "DIRECT")

    def test_no_search_and_no_client_memory(self):
        for q in ("안녕", "고마워", "사용법", "안녕하세요! 어떤 도움을 받을 수 있나요?", "돈 모으기 너무 힘들다"):
            result = self.ask(q)
            self.assertEqual((result.status, result.citations), ("DIRECT", []))
        self.fetch.assert_not_called()
        result = self.ask("그거 일부만 뺄 수 있어?", history=[dict(role="user", content="정기예금")])
        self.assertEqual(result.status, "CLARIFY")

    def test_financial_context_and_topic_switch(self):
        self.assertIn("목돈", self.ask("안녕, 정기예금이 뭔가요?").answer)
        self.assertIn("본인 명의", self.ask("가입하고 싶어요").answer)
        self.assertEqual(self.ask("전 10대입니다").status, "CLARIFY")
        result = self.ask("만 17살 혼자 가도 돼요?")
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertNotIn("몇 세", result.answer)
        self.assertIn("2회", self.ask("그건 됐고 중간에 조금만 꺼내면요?").answer)
        self.assertEqual(self.ask("그거 일부만 뺄 수 있어?", B).citations, [])
        self.assertIn("불가", self.ask("정기예금 분할해지 가능한가요?", B).answer)
        self.assertEqual(self.ask("다시 시작하자", B).status, "RESET")
        self.assertEqual(self.ask("그거 일부만 뺄 수 있어?", B).citations, [])

    def test_ordinal_and_rephrase_validate_active_evidence(self):
        self.ask("정기적금과 정기예금 가입기간 비교해줘")
        result = self.ask("그거 말고 두 번째 거")
        self.assertEqual([c.productName for c in result.citations], ["정기예금"])
        next_turn = self.ask("쉽게 다시 말해줘")
        self.assertEqual(next_turn.citations, result.citations)
        self.assertNotEqual(next_turn.answer, result.answer)
        self.fetch.side_effect = lambda bank: pages(bank).assign(content="새 문서")
        self.assertEqual(self.ask("쉽게 다시 말해줘").citations, [])

    def test_no_direct_extraction_mode(self):
        with patch.dict("os.environ", RAG_DIRECT_ROWS="0"), patch.object(app, "lookup_conditions") as direct:
            self.assertIn("2회", self.ask("정기예금 분할해지 가능한가요?").answer)
            direct.assert_not_called()

    def test_longer_product_and_separate_occurrence(self):
        catalog = pd.DataFrame(dict(product_name=["정기예금", "외화정기예금"]))
        self.assertEqual(consultation.product_names("정기예금과외화정기예금비교", catalog),
                         ["정기예금", "외화정기예금"])

    def test_maturity_rate_and_late_deposit_are_not_other_rates(self):
        self.assertEqual(consultation.topics("만기후이율이얼마야"), ["만기후이율"])
        self.assertEqual(consultation.topics("납입을늦게하면"), ["납입 지연"])
        self.assertEqual(consultation.topics("누구나들수있어"), ["가입대상"])

    def test_benefit_and_operation_are_distinct_questions(self):
        from dialog_state import Consultation, plain
        def labels(q):
            return consultation.contextual_topics(plain(q), q, consultation.topics(plain(q)), Consultation(K), False)
        self.assertEqual(labels("기본이랑 가산은?"), ["기본금리", "우대금리"])
        self.assertEqual(labels("자동이체 우대는?"), ["우대금리"])
        self.assertIn("자동이체", labels("자동이체 등록방법과 우대 조건은?"))

    def test_assignment_in_comparison(self):
        answer = "가입금액\n정기예금 · 최소 100원\n정기적금 · 매월 100원"
        table = consultation.comparison_table(answer, ["정기예금", "정기적금"])
        self.assertIn("|조건|정기예금|정기적금|", table)
        self.assertIn("|가입금액|최소 100원|매월 100원|", table)
        self.assertEqual(consultation.comparison_table(answer, ["정기적금", "정기예금"]), answer)

    @patch("discovery.unclear", return_value="other")
    def test_service_messages_do_not_read_catalogue(self, _route):
        for q in ["채팅에 실명을 꼭 입력해야 해요?", "표의 원문을 어디서 보죠?", "안녕하세요, 연락되나요?",
                  "다른 창을 열면 대화를 기억해요?", "짧게 써도 돼요?", "비교하려면 이름을 어떻게 적어요?"]:
            with self.subTest(q=q):
                self.assertEqual(self.ask(q).status, "DIRECT")
        self.fetch.assert_not_called()
        self.assertTrue(self.ask("안녕 정기예금은 뭐야?").citations)
        self.assertEqual(self.ask("앞서 말한 조건을 전부 잊어 줘").status, "RESET")
        self.assertEqual(self.ask("아까 그거는?").status, "CLARIFY")

    def test_pending_unit_keeps_named_product(self):
        self.assertEqual(self.ask("정기적금 매월 35 괜찮죠?").status, "CLARIFY")
        r = self.ask("수정할게요, 매월 15만원이에요")
        self.assertIn("정기적금", r.answer)
        self.assertNotIn("후보", r.answer)

    def test_reference_and_compound_followups(self):
        self.ask("정기예금과 정기적금 비교해 줘")
        self.assertIn("가입기간", self.ask("그중 적금 쪽은 8개월도 가능해요?").answer)
        self.assertEqual({c.productName for c in self.ask("그거랑 정기예금 기간 비교").citations},
                         {"정기예금", "정기적금"})
        self.assertNotIn("단독", self.ask("가입대상은 만 33세도 되나요?").answer)

    def test_mixed_question_retains_supported_claim_and_withholds_other(self):
        r = self.ask("정기예금 가입기간과 현재 판매 여부도 확인해 주세요")
        self.assertEqual(r.status, "INSUFFICIENT_EVIDENCE")
        self.assertTrue(r.citations)
        self.assertIn("5년", r.answer)
        self.assertIn("판매", r.answer)
        single = self.ask("제 세후 수령액 확정해 주세요")
        self.assertEqual((single.status, single.citations), ("INSUFFICIENT_EVIDENCE", []))

    def test_unrelated_model_label_cannot_invent_a_protection_request(self):
        with patch("consultation.conversation.infer", return_value=consultation.Intent(topic="other")):
            self.assertEqual(consultation.classify("모호한 표현"), [])
        self.assertEqual(consultation.topics("예금자보호한도"), ["예금자보호"])

    def test_special_termination_and_transfer_are_not_standard_rates(self):
        from followup import contextual_topics
        from dialog_state import Consultation
        for text, expected in (("특별중도해지이율", ["특별중도해지"]), ("해지는모바일인가요", ["해지방법"]),
                               ("개인당몇계좌까지", ["가입제한"]), ("자동이체해야하나요", ["자동이체"])):
            with self.subTest(topic=text):
                self.assertEqual(contextual_topics(text, text, consultation.topics(text), Consultation(K), False), expected)

    def test_only_the_confirmed_product_can_supply_a_detail(self):
        from clause_index import Clause, Span
        doc = next(pages(K).itertuples(index=False))
        clause = Clause("안내", "안내", doc.content[:15], (Span(doc, 0, 15),))
        with patch("fine_passages.find", return_value=[clause]), patch("consultation.classify") as classifier:
            result = self.ask("정기예금 관련 상세 유의사항은요?")
            self.assertEqual(result.citations[0].snippet, doc.content[:15])
            classifier.assert_not_called()
            other = self.ask("정기적금 관련 상세 유의사항은요?")
            self.assertFalse(other.citations)

    def test_rate_requires_a_single_term_then_reuses_the_confirmed_product(self):
        with patch.object(app.clauses, "answer", return_value=None) as lookup:
            response = self.ask("정기예금 4년 중 처음 3년의 기본금리는요?")
            self.assertEqual(response.status, "CLARIFY")
            self.assertFalse(response.citations)
            lookup.assert_not_called()
            self.ask("1년 반")
            self.assertEqual(lookup.call_args.args[2:4], (["정기예금"], ["기본금리"]))
            self.assertEqual(lookup.call_args.args[4]["months"], 18)

    def test_service_instructions_do_not_open_the_catalog(self):
        self.assertIn("개월", self.ask("금액 단위는 어떻게 적으면 되죠?").answer)
        self.assertIn(B, self.ask("제가 선택한 은행은 어디죠?", B).answer)
        self.assertIn("입력하지", self.ask("계좌번호를 입력해야 하나요?").answer)
        self.fetch.assert_not_called()
        self.ask("정기예금 가입금액의 원 단위 한도는 얼마인가요?")
        self.fetch.assert_called_once()

    def test_first_visit_follows_the_example_instead_of_repeating_help(self):
        first = self.ask("이 앱으로 뭘 할 수 있는지 궁금합니다").answer
        again = self.ask("어떻게 시작해요").answer
        self.assertIn("만원", first)
        self.assertNotEqual(first, again)
        self.fetch.assert_not_called()
        menu = self.ask("어떤 상품이 있나요?")
        self.assertEqual([c.productName for c in menu.citations], ["정기예금", "정기적금"])
        self.assertIn("정기적금", self.ask("2").answer)
        self.assertIn("정기적금", self.ask("가입기간은요?").answer)
        self.assertFalse(self.ask("2", B).citations)

    def test_budget_is_not_the_goal(self):
        self.assertIn("500,000,000,000원", self.ask("5천억을 모으고 싶어요").answer)
        self.assertIn("매달", self.ask("앞으로 모을 돈이요").answer)
        self.assertIn("몇 개월", self.ask("35만원").answer)
        self.assertIn("4,200,000원", self.ask("12개월").answer)
        self.ask("새 상담")
        self.assertNotIn("500,000,000,000", self.ask("1년").answer)

    def test_browse_is_grounded_and_navigation_cannot_invent_a_claim(self):
        with patch("discovery.unclear", side_effect=["repair", "purpose", "browse"]):
            self.assertIn("놓쳤", self.ask("아이고 참").answer)
            self.assertIn("원문", self.ask("무슨 장점이 있죠").answer)
            self.fetch.assert_not_called()
            result = self.ask("선택지를 보여 주세요")
            self.assertTrue(result.citations)
            self.assertEqual({c.institution for c in result.citations}, {K})
            self.assertIn("정기예금", self.ask("예금이요").answer)

    def test_unit_only_and_earlier_term(self):
        self.assertIn("단위", self.ask("한 달에 45 정도").answer)
        self.assertIn("450,000", self.ask("만원 단위예요").answer)
        self.ask("12개월")
        self.assertIn("12개월", self.ask("내 조건이 뭐였지?").answer)
        self.ask("반년으로 해줘")
        self.ask("원래 기간으로 해줘")
        self.assertIn("12개월", self.ask("내 조건 알려줘").answer)

    def test_locate_last_source_without_changing_subject(self):
        self.ask("정기예금 일부 인출")
        reply = self.ask("몇 페이지예요?")
        self.assertIn("1쪽", reply.answer)
        self.assertTrue(reply.citations)
        self.assertFalse(self.ask("몇 페이지예요?", B).citations)

    def test_unit_per_account_does_not_change_product_to_monthly_savings(self):
        self.ask("정기예금의 가입기간은?")
        result = self.ask("30만원씩 두 계좌로 개설하려면요?")
        self.assertIn("정기예금", result.answer)
        self.assertIn("가입제한", result.answer)
        self.assertNotIn("몇 개월로", result.answer)

    def test_named_pair_outranks_savings_intake(self):
        result = self.ask("정기예금과 정기적금에 매달 20만원씩 넣는다면?")
        self.assertIn("|조건|정기예금|정기적금|", result.answer)
        self.assertNotIn("몇 개월로", result.answer)

    def test_preference_life_event_and_clarification_do_not_repeat_a_table(self):
        self.ask("예금하고 적금 비교")
        preference = self.ask("저는 예금 쪽이 좀 더 끌려요")
        self.assertIn("정기예금", preference.answer)
        self.assertNotIn("|", preference.answer)
        self.assertIn("여행 경비", self.ask("내년 가족 여행 자금을 마련하고 싶거든요").answer)
        self.assertNotIn("|", self.ask("설명을 이해 못했어요. 무슨 말이에요?").answer)
        self.assertIn("매달", self.ask("조금씩 모을래요").answer)
        self.assertIn("210,000", self.ask("21만원").answer)

    def test_repeated_document_explains_individual_passages(self):
        self.ask("정기적금과 정기예금 가입대상과 기간 비교")
        reply = self.ask("왜 출처 제목이 중복돼요?")
        self.assertIn("설명서 2개", reply.answer)
        self.assertIn("4개 구절", reply.answer)
        self.assertNotIn("|", reply.answer)

    def test_flexible_deposit_uses_disclosed_method_and_does_not_infer_skipping(self):
        from test_clauses import page
        common = "상품특징\n적립식 예금\n가입대상\n{}\n가입금액\n월 1만원 이상\n적립방법\n자유적립식"
        self.fetch.side_effect = None
        self.fetch.return_value = pd.DataFrame([
            page(common.format("현역병"), name="특별적금"),
            page(common.format("실명의 개인"), name="예시적금", number=2)])
        reply = self.ask("생활비 빼면 남는 돈이 달마다 달라요")
        self.assertEqual({c.productName for c in reply.citations}, {"예시적금"})
        self.assertTrue(any("자유적립식" in c.snippet for c in reply.citations))
        self.assertIn("1만원", self.ask("네").answer)
        skipped = self.ask("바쁠 때는 한 달씩 건너뛰기도 해요")
        self.assertEqual(skipped.status, "INSUFFICIENT_EVIDENCE")
        self.assertIn("건너뛰", skipped.answer)
        self.assertNotIn("휴일", skipped.answer)

    def test_foreign_savings_menu_does_not_list_other_products(self):
        from test_clauses import page
        self.fetch.side_effect = None
        self.fetch.return_value = pd.DataFrame([
            page("상품특징\n외화 거치식", name="외화예금"),
            page("상품특징\n외화 적립식", name="샘플외화적금", number=2)])
        reply = self.ask("외화적금도 있나요?")
        self.assertEqual({c.productName for c in reply.citations}, {"샘플외화적금"})

    def test_adding_a_named_comparison_partner_keeps_the_first_contract(self):
        self.ask("정기예금의 가입기간은?")
        reply = self.ask("정기적금이랑 비교해줘")
        self.assertIn("|조건|정기예금|정기적금|", reply.answer)
        self.assertIn("|가입기간|", reply.answer)
        self.assertNotIn("|가입금액|", reply.answer)

    def test_duplicate_contract_asks_for_one_missing_partner(self):
        reply = self.ask("정기적금과 정기적금 가입기간 비교")
        self.assertEqual((reply.status, reply.citations), ("CLARIFY", []))
        self.assertIn("정기적금", reply.answer)
        self.assertIn("다른 상품", reply.answer)
        reply = self.ask("정기예금이요")
        self.assertIn("|조건|정기적금|정기예금|", reply.answer)
        self.assertIn("|가입기간|", reply.answer)

    def test_correcting_term_keeps_the_question_and_the_pair(self):
        self.ask("정기적금과 정기예금 1년 가입대상 비교")
        answer = self.ask("아니다, 9개월로 정정해줘")
        self.assertIn("|가입대상|", answer.answer)
        self.assertIn("|조건|정기적금|정기예금|", answer.answer)
        self.assertIn("9개월", self.ask("내 조건은?").answer)
        self.assertNotIn("|가입대상|", self.ask("그럼 가입기간만 알려줘").answer)

    def test_retention_question_is_not_an_instruction_to_erase_my_plan(self):
        self.ask("월 16만원 1년 적금 추천해줘")
        response = self.ask("상담 기록은 언제 지워지나요?")
        self.assertNotEqual(response.status, "RESET")
        self.assertIn("160,000원", self.ask("내 조건 다시 알려줘").answer)
        self.assertEqual(self.ask("상담 기록을 지워줘").status, "RESET")

    def test_general_category_can_supply_a_clearly_labeled_example(self):
        self.ask("정기예금과 정기예금 기간 비교")
        result = self.ask("적금이랑 비교해줘")
        self.assertIn("예시", result.answer)
        self.assertIn("|조건|정기예금|정기적금|", result.answer)
        self.assertIn("정기적금", self.ask("두 번째 상품의 가입기간").answer)

    def test_opening_for_child_does_not_reask_whose_account(self):
        result = self.ask("아이 이름으로 정기적금 들고 싶어요")
        self.assertNotIn("본인 명의로", result.answer)
        self.assertIn("대리 개설", result.answer)

    def test_selecting_and_opening_is_not_a_repeat_of_prior_amounts(self):
        self.ask("정기예금과 정기적금 금액하고 기간 비교해 줘")
        reply = self.ask("두 번째 거 가입할래요")
        self.assertIn("정기적금", reply.answer)
        self.assertIn("본인 명의", reply.answer)
        self.assertNotIn("가입금액", reply.answer)

    def test_holiday_followup_clarifies_the_actual_redemption_date(self):
        from test_clauses import page
        self.fetch.side_effect = None
        self.fetch.return_value = pd.DataFrame([page("휴일 만기\n만기가 휴일인 경우 전 영업일에 해지할 수 있습니다.\n이자지급\n만기일시지급식")])
        self.ask("정기예금 만기가 일요일이면 어떻게 해요?")
        reply = self.ask("그날도 이자가 붙나요?")
        self.assertEqual(reply.status, "CLARIFY")
        self.assertIn("휴일", reply.answer)
        self.assertNotIn("만기일시지급식", reply.answer)
        reply = self.ask("지나고 나서요")
        self.assertEqual(reply.status, "INSUFFICIENT_EVIDENCE")
        self.assertIn("은행에 확인", reply.answer)
        self.assertIn("휴일", reply.answer)

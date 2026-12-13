from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import app
from dialog_state import sessions
from test_consultation import K, B, pages


class TabStateTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", RAG_GENERATION_MODE="local", RAG_DIALOG_VERSION="08",
                                     RAG_REALIZE="0"))
        self.enterContext(patch.object(app, "fetch_documents", side_effect=pages))
        self.key = str(uuid4())

    def ask(self, text, token="", key=None, bank=K):
        return app.ask(app.AskRequest(question=text, sessionId=key or self.key, bank=bank, tabState=token))

    def test_original_tab_only_and_no_server_cache(self):
        token = self.ask("정기예금 가입기간은").tabState
        self.assertTrue(token)
        self.assertNotIn(self.key, sessions.items)
        for _ in range(15):
            token = self.ask("감사합니다", token).tabState
        with patch("dialog_state.monotonic", return_value=10**12):
            self.assertIn("2회", self.ask("조금만 인출하려고요. 일부 인출 되나요?", token).answer)
        self.assertFalse(self.ask("일부만 뺄 수 있나요?").citations)
        self.assertNotIn(self.key, sessions.items)
        self.assertEqual(self.ask("새 상담", token).tabState, "")

    def test_rejects_rebinding_changes_and_restart(self):
        token = self.ask("정기예금 가입기간은", "").tabState
        for other in [self.ask("일부 인출", token, bank=B), self.ask("일부 인출", token, key=str(uuid4())),
                      self.ask("일부 인출", "?" + token[1:]), self.ask("일부 인출", token[2:])]:
            self.assertEqual((other.status, other.tabState, other.citations), ("RESET", "", []))
        with patch("tab_state._KEY", b"another process"):
            self.assertEqual(self.ask("일부 인출", token).status, "RESET")

    def test_unknown_product_drops_references_but_preserves_customer_plan(self):
        for name in ("가상정기예금", "가상상품적금"):
            with self.subTest(name=name):
                token = self.ask("매달 31만원씩 1년 적금 추천해줘").tabState
                token = self.ask("정기예금 가입기간", token).tabState
                failed = self.ask(name + "은 가입기간이 어떻게 돼?", token)
                self.assertEqual(failed.status, "CLARIFY")
                self.assertFalse(failed.citations)
                check = self.ask("내 조건은 뭐였어?", failed.tabState)
                self.assertIn("310,000원", check.answer)
                self.assertIn("12개월", check.answer)
                self.assertFalse(self.ask("그 상품 일부 인출은?", check.tabState).citations)

    def test_age_documents_are_not_a_savings_goal(self):
        token = self.ask("정기예금에 가입하고 싶어요").tabState
        token = self.ask("만 16세인데 혼자 갈 수 있나요?", token).tabState
        result = self.ask("그때 준비물은 뭐예요?", token)
        self.assertNotIn("모아 둔 돈", result.answer)
        self.assertIn("서류", result.answer)
        self.assertIn("16세", self.ask("내 조건은?", result.tabState).answer)

    def test_purpose_and_budget_in_one_turn_survive_correction(self):
        token = self.ask("여행비 모으려고 매달 24만원씩 넣을래요").tabState
        token = self.ask("일 년이요", token).tabState
        token = self.ask("아니 19만원으로 바꿔줘", token).tabState
        saved = self.ask("내 조건 다시 알려줘", token)
        self.assertIn("여행 경비", saved.answer)
        self.assertIn("190,000원", saved.answer)
        self.assertNotIn("240,000원", saved.answer)
        self.assertIn("12개월", saved.answer)
        self.assertIn("여행 경비", self.ask("무슨 목적으로 모은다고 했지?", saved.tabState).answer)

    def test_repeated_question_about_service_gives_a_concrete_example(self):
        first = self.ask("이걸 쓰면 뭐가 편해지나요?")
        second = self.ask("내가 직접 설명서 읽는 거랑 뭐가 달라요?", first.tabState)
        self.assertNotEqual(first.answer, second.answer)
        self.assertFalse(second.citations)

    def test_projection_is_derived_from_current_plan(self):
        token = self.ask("목표는 500만원이에요").tabState
        token = self.ask("앞으로 모을 거예요", token).tabState
        token = self.ask("매달 20만원", token).tabState
        token = self.ask("일 년", token).tabState
        self.assertIn("2,600,000원", self.ask("얼마 부족해?", token).answer)
        token = self.ask("목표는 600만원", token).tabState
        self.assertNotIn("2,600,000원", self.ask("얼마 부족해?", token).answer)
        token = self.ask("앞으로 모을 돈", token).tabState
        token = self.ask("한 달에 25만원", token).tabState
        token = self.ask("6개월", token).tabState
        self.assertIn("4,500,000원", self.ask("얼마 부족해?", token).answer)

    def test_ambiguous_amount_change_needs_a_role_and_stays_in_tab(self):
        from tab_state import restore
        token = self.ask("매달 18만원씩 1년 적금 추천해 줘").tabState
        token = self.ask("카드 실적은 42만원인데 우대 조건은?", token).tabState
        r = self.ask("아니 32만원으로 수정해줘", token)
        self.assertEqual(r.status, "CLARIFY")
        self.assertIn("월 납입액", r.answer)
        self.assertIn("카드 실적", r.answer)
        before = restore(r.tabState, self.key, K)
        self.assertEqual(before.get("monthly"), 180000)
        self.assertEqual(before.get("카드 실적"), 420000)
        r = self.ask("카드 실적이요", r.tabState)
        r = self.ask("내가 말한 조건은?", r.tabState)
        self.assertIn("320,000", r.answer)
        self.assertIn("180,000", r.answer)
        self.assertIn("12개월", r.answer)
        self.assertNotIn("420,000", r.answer)
        self.assertNotIn("320,000", self.ask("내가 말한 조건은?").answer)

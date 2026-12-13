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

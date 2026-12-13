"""A busy classifier must not queue another tab or replace a confirmed selection."""
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import app
import consultation
import conversation
from test_consultation import K, pages


class PreviewTests(TestCase):
    def test_an_example_is_given_without_inference_or_catalogue(self):
        sid = str(uuid4())
        state = ""
        with patch("app.fetch_documents", side_effect=pages) as fetch, patch("conversation.infer") as model:
            for text in ("질문 예시 좀", "예를 간단하게 들어줄래?", "한 가지 예로 보여줄 수 있어?"):
                r = app.ask(app.AskRequest(sessionId=sid, bank=K, tabState=state, question=text))
                self.assertIn("매달", r.answer)
                self.assertFalse(r.citations)
                state = r.tabState
            model.assert_not_called()
            fetch.assert_not_called()
            r = app.ask(app.AskRequest(sessionId=sid, bank=K, tabState=state, question="정기예금 가입기간 예시"))
            self.assertTrue(r.citations)

    def test_slow_classifier_does_not_build_a_queue_or_return_a_late_topic(self):
        started, resume = Event(), Event()

        def wait_for_model(*args):
            started.set()
            resume.wait(3)
            return consultation.Intent(topic="fee")

        with patch.dict("os.environ", RAG_CLASSIFY_TIMEOUT_MS="40"), patch.object(conversation, "infer", side_effect=wait_for_model) as model:
            try:
                self.assertEqual(consultation.classify("가상의 문의"), [])
                self.assertTrue(started.wait(1))
                self.assertEqual(consultation.classify("다른 문의"), [])
                self.assertEqual(model.call_count, 1)
            finally:
                resume.set()
            self.assertTrue(conversation._classifier_slot.acquire(timeout=1))
            conversation._classifier_slot.release()
            self.assertEqual(consultation.classify("새 요청"), ["수수료"])

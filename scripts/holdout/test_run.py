import argparse
import json
import unittest
from uuid import UUID

from run import local_url, replay


class ReplayTest(unittest.TestCase):
    def test_live_history_and_boundaries(self):
        calls = []
        downloads = []

        def fake(url, payload=None):
            if payload is None:
                downloads.append(url)
                return b"mock"
            calls.append((url, payload))
            return json.dumps(dict(answer=f"response {len(calls)}", citations=[dict(documentId=7)])).encode()

        turns = [dict(question=str(i), bank="A" if i < 3 else "B", action=action)
                 for i, action in enumerate(["ask", "reset", "ask", "switch", "ask", "new", "fault"])]
        rows = list(replay(dict(id="fixture", turns=turns), "main/ask", "other/ask", fake))
        self.assertEqual(len(rows), 7)
        self.assertEqual([len(p["history"]) for _, p in calls], [0, 2, 4, 0, 2, 0, 2])
        self.assertEqual(calls[2][1]["history"][-1], dict(role="assistant", content="response 2"))
        self.assertEqual(len({UUID(r["sessionId"]) for r in rows}), 3)
        self.assertEqual(calls[6][0], "other/ask")
        self.assertEqual(downloads[-1], "other/documents/7/download?bank=B")

    def test_no_fabricated_followup_or_fault(self):
        def offline(*args):
            raise TimeoutError()

        turns = [dict(question="q", bank="A", action=a) for a in ("ask", "ask", "new")]
        rows = list(replay(dict(id="fixture", turns=turns), "main", None, offline))
        self.assertEqual([r["error"] for r in rows], ["TimeoutError", "missing_history", "TimeoutError"])
        turns[0]["action"] = "fault"
        self.assertEqual(next(replay(dict(id="fixture", turns=turns), "main", None, offline))["error"],
                         "missing_fault_url")

    def test_local_only(self):
        for url in ("http://example.com:8080/api/ask", "http://localhost:8000/ask",
                    "http://localhost:8080/api/ask?key=x"):
            with self.assertRaises(argparse.ArgumentTypeError):
                local_url(url)
        self.assertTrue(local_url("http://127.0.0.1:8080/api/ask"))

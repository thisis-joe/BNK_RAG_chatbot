import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from pydantic import ValidationError

import app


class BankScopeTest(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = lambda cur, row: dict(zip([col[0] for col in cur.description], row))
        db.execute("""create table financial_documents
                   (id, title, category, institution, product_name, product_type, source, source_url, content)""")
        self.db = db

        class Cursor:
            def execute(self, sql, params):
                self.result = db.execute(sql.replace("%s", "?"), params)

            def fetchall(self):
                return self.result.fetchall()

            def fetchone(self):
                return self.result.fetchone()

            def close(self):
                self.result.close()

        class Connection:
            def cursor(self):
                return closing(Cursor())

            def close(self):
                pass

        self.enterContext(patch.object(app, "db_connection", lambda: closing(Connection())))
        self.enterContext(patch.dict("os.environ", RAG_RETRIEVAL_MODE="tfidf", RAG_GENERATION_MODE="template"))

    def add(self, bank, marker):
        self.db.execute("""insert into financial_documents values
                        (?, '정기예금', '예금', ?, '정기예금', '예금', ?, null, ?)""",
                        (self.db.total_changes + 1, bank, app.LIVE_SOURCE, "정기예금 가입기간 " + marker))

    def test_bank_required(self):
        for fields in ({}, {"bank": "기타"}):
            with self.assertRaises(ValidationError):
                app.AskRequest(question="정기예금", **fields)

    def test_same_product_separate_evidence(self):
        self.add("BNK부산은행", "부산전용")
        self.add("BNK경남은행", "경남전용")
        for graph in (app.compiled_graph, None):
            with patch.object(app, "compiled_graph", graph):
                for bank, marker in (("BNK부산은행", "부산전용"), ("BNK경남은행", "경남전용")):
                    result = app.ask(app.AskRequest(bank=bank, question="정기예금 가입기간"))
                    self.assertEqual([c.institution for c in result.citations], [bank])
                    self.assertIn(marker, result.answer)
                    self.assertNotIn("경남전용" if marker == "부산전용" else "부산전용", result.answer)

    def test_no_other_bank_fallback(self):
        self.add("BNK부산은행", "부산전용")
        result = app.ask(app.AskRequest(bank="BNK경남은행", question="정기예금"))
        self.assertEqual(result.status, "NO_DOCUMENTS")
        self.assertEqual(result.citations, [])

    def test_bank_in_question_cannot_override_selection(self):
        for question in ("경남은행 정기예금", "부산은행과 경남은행 비교"):
            result = app.ask(app.AskRequest(bank="BNK부산은행", question=question))
            self.assertEqual(result.status, "DIRECT")
            self.assertEqual(result.citations, [])

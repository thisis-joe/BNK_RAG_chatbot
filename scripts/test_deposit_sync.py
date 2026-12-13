"""Offline checks. Run with PYTHONPATH=rag-service:scripts python -m unittest discover -s scripts."""
import hashlib
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import fitz
from bs4 import BeautifulSoup

from deposit_schedule import next_run
from deposit_sources import Document, busan_docs, kn_page
from sync_deposits import prepare


def pdf(text):
    with fitz.open() as file:
        file.new_page().insert_text((50, 50), text)
        return file.tobytes()


class DepositSyncTest(unittest.TestCase):
    def test_seoul_clock(self):
        before = datetime(2026, 12, 13, 16, 59, tzinfo=timezone.utc)
        self.assertEqual(next_run(before).isoformat(), "2026-12-14T02:00:00+09:00")
        self.assertEqual(next_run(next_run(before)).isoformat(), "2026-12-15T02:00:00+09:00")

    def test_busan_excludes_closed_and_merges_shared_links(self):
        rows = "".join(f'<tr><td class="txt-l">{name}</td><td><a title="약관 다운로드" '
                       f'FileName="/vupload/{path}.pdf"></a></td></tr>'
                       for name, path in [("적금", "a"), ("예금", "a"), ("예금(판매 중단)", "b")])
        docs = busan_docs(BeautifulSoup(rows, "html.parser"), "거치식예금")
        self.assertEqual([doc.name for doc in docs], ["약관"])

    def test_kn_reads_both_identifiers(self):
        html = """<tr><td>21</td><td class="tal"><a onclick="javascript:fncFileDown('001', '22');">
                  정기예금 상품설명서</a></td></tr>"""
        [(number, doc)] = kn_page(BeautifulSoup(html, "html.parser"))
        self.assertEqual((number, doc.product), (21, "정기예금"))
        self.assertIn("AGRM_FOM_SRC_DTL_NO=001&ANEX_FIL_SRNO=22", doc.url)
        with self.assertRaises(ValueError):
            kn_page(BeautifulSoup("", "html.parser"))

    def test_same_url_changed_content_and_failed_replacement(self):
        doc = Document("BNK경남은행", "예금", "정기예금 상품설명서", "https://example.org/test.pdf")
        data = pdf("revision 1")
        digest = hashlib.sha256(data).hexdigest()
        current = {doc: digest}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.assertEqual(prepare([doc], lambda _: data, current, directory), ({}, set()))
            changed, _ = prepare([doc], lambda _: pdf("revision 2"), current, directory)
            self.assertNotEqual(changed[doc][0], digest)
            for invalid in (b"<html>", data[:100], pdf("")):
                with self.assertRaises(ValueError):
                    prepare([doc], lambda _: invalid, current, directory)
            self.assertEqual((directory / (digest + ".pdf")).read_bytes(), data)
            with self.assertRaises(ValueError):
                prepare([], lambda _: data, current, directory)

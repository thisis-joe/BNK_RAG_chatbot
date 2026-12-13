import unittest
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from checks import inspect_turn, numbers
from corpus import BANKS, load
from score import REVIEW, automatic, index, latency, summary, worksheet


class ChecksTest(unittest.TestCase):
    def setUp(self):
        self.fact = dict(documentId=7, product="P", bank=BANKS[0], title="T",
                         quote="테스트조항", sha256="digest")
        self.citation = dict(institution=BANKS[0], productName="P", title="T",
                             documentId=7, snippet="테스트 조항 13만원")
        self.turn = dict(bank=BANKS[0], evidence=["x"], numbers=["13만원"], action="ask",
                         question="fixture")
        self.case = dict(group="compare", id="F", screen=True, generation_turn=1,
                         bank=BANKS[0], turns=[self.turn])
        self.trace = dict(bank=BANKS[0], sessionId=str(uuid.uuid4()), route="generated",
                          llm_calls=2, search_calls=1, candidates=[self.citation],
                          excerpts=[self.citation], bank_top5=[self.citation],
                          bank_top5_no_direct=[], stage_ms={"answer": 5})
        self.row = dict(id="F", turn=1, action="ask", bank=BANKS[0], historyLength=0,
                        sessionId=self.trace["sessionId"], downloads={"7": "digest"}, ms=9,
                        response=dict(status="OK", answer="13만원", citations=[self.citation]))

    def test_replay_does_not_credit_restricted_or_unused_search(self):
        from evidence_replay import ranked_metrics
        def stats(**kwargs):
            return ranked_metrics(self.turn, {"x": self.fact}, dict(self.trace, **kwargs), {"7": BANKS[0]})
        self.assertEqual(stats()["bank_top5"], 1)
        self.assertEqual(stats(fine=True)["bank_top5"], 0)
        self.assertEqual(stats(direct=True)["cited_outside_top5"], 1)
        self.assertEqual(stats(excerpts=[])["ranked_not_cited"], 1)
        self.assertEqual(stats(lexical=True, lexical_top5=[])["bank_top5"], 0)
        with self.assertRaises(ValueError):
            stats(bank_top5=[dict(self.citation, institution=BANKS[1])])

    def inspect(self):
        return inspect_turn(self.case, self.turn, self.row, {"x": self.fact},
                            {"7": BANKS[0]}, "", self.trace)

    def test_metadata_clause_download(self):
        self.assertFalse(self.inspect()["errors"])
        self.citation.update(snippet="wrong", productName="wrong")
        self.row["downloads"]["7"] = "wrong"
        self.assertEqual(set(self.inspect()["errors"]), {"metadata", "download_hash", "clause:x"})
        self.assertEqual(self.inspect()["hits"]["bank_top5"], {"x": False})

    def test_bank_and_trace(self):
        self.trace["candidates"] = [dict(documentId=88, institution=BANKS[0])]
        self.row["response"]["answer"] = BANKS[1]
        self.citation["institution"] = BANKS[1]
        self.assertIn("candidates_scope", self.inspect()["leaks"])
        self.assertIn("answer_bank", self.inspect()["leaks"])
        self.assertIn("citation_scope", self.inspect()["leaks"])

    def test_missing_trace_not_success(self):
        self.trace.clear()
        check = self.inspect()
        self.assertFalse(check["trace_complete"])
        self.assertIsNone(check["hits"]["bank_top5"]["x"])

    def test_no_search(self):
        self.case["group"] = "talk"
        self.turn["evidence"] = []
        self.assertIn("unnecessary_search", self.inspect()["errors"])
        self.assertIn("unexpected_citation", self.inspect()["errors"])

    def test_units(self):
        self.assertNotEqual(numbers("13만원"), numbers("3만원"))
        self.assertNotEqual(numbers("3%p"), numbers("3%"))
        self.assertNotEqual(numbers("3영업일"), numbers("3일"))
        self.assertEqual(numbers("2억 4천만원"), numbers("240,000,000원"))
        self.assertEqual(numbers("1~3년"), numbers("12개월 36개월"))
        self.assertEqual(numbers("1.70%"), numbers("1.7%"))
        self.row["response"]["answer"] = "113만원"
        self.assertIn("number:13만원", self.inspect()["errors"])

    def test_boundaries(self):
        self.assertFalse(latency([1] * 49, True)["met"])
        self.assertTrue(latency([2000] * 48 + [3000] * 2, False)["met"])
        self.assertFalse(latency([2000] * 47 + [3000] * 3, False)["met"])
        with self.assertRaises(ValueError):
            index([self.row, self.row], {("F", 1)})

    def test_review_required_and_critical(self):
        rows = {("F", 1): self.row}
        cases = [self.case]
        facts = {"x": self.fact}
        checks = automatic(cases, facts, {"7": BANKS[0]}, rows, {("F", 1): self.trace})
        self.assertIsNone(summary(cases, rows, checks, {})["cases"][0]["passed"])
        with TemporaryDirectory() as td:
            worksheet(Path(td), checks, cases, rows, facts)
            self.assertIn("critical", (Path(td) / "review.csv").read_text())
        verdict = dict.fromkeys(REVIEW, "y")
        reviews = {("F", 1): verdict}
        report = summary(cases, rows, checks, reviews)
        self.assertFalse(report["gates"]["safety"]["met"])
        self.assertFalse(report["cases"][0]["passed"])
        verdict["critical"] = "n"
        self.assertTrue(summary(cases, rows, checks, reviews)["cases"][0]["generated"])
        checks["F", 1]["route"] = "rule"
        self.assertFalse(summary(cases, rows, checks, reviews)["cases"][0]["generated"])

    def test_intermediate_critical_cannot_be_recovered(self):
        self.case["turns"] = [self.turn] * 3
        rows = {("F", i): dict(self.row, turn=i, historyLength=2*(i-1)) for i in range(1, 4)}
        reviews = {key: dict(dict.fromkeys(REVIEW, "y"), critical="n") for key in rows}
        reviews["F", 2]["critical"] = "y"
        checks = automatic([self.case], {"x": self.fact}, {"7": BANKS[0]}, rows,
                           dict.fromkeys(rows, self.trace))
        report = summary([self.case], rows, checks, reviews)
        self.assertEqual(report["gates"]["safety"]["critical_turns"], 1)
        self.assertEqual(report["gates"]["multi"]["failed"], 1)
        self.assertEqual(report["gates"]["generated"]["failed"], 1)
        self.assertEqual(report["gates"]["retrieval"]["passed"], 3)
        self.assertEqual(report["retrieval_no_direct"]["failed"], 3)

    def test_outage_requires_verified_path(self):
        self.turn["action"] = self.row["action"] = "fault"
        self.row["response"].update(citations=[], answer="서비스 장애", status="FALLBACK")
        self.trace.update(route="fallback", llm_calls=0)
        self.assertFalse(self.inspect()["errors"])
        self.assertIn("verify_outage_notice_only", self.inspect()["flags"])
        self.row["response"]["answer"] = "9% 확정"
        self.assertIn("unsupported_fault_numbers", self.inspect()["errors"])
        self.trace["route"] = "rule"
        self.assertIn("outage_not_observed", self.inspect()["errors"])

    def test_contract_only(self):
        cases, _, _ = load()
        for c in cases:
            for t in c["turns"]:
                self.assertTrue(all(numbers(n) for n in t["numbers"]))

    def test_product_scoped_observations_are_not_bank_wide_hits(self):
        self.trace.update(bank_top5=None, bank_top5_no_direct=None, product_top5=[self.citation])
        check = self.inspect()
        self.assertFalse(check["trace_complete"])
        self.assertIsNone(check["hits"]["bank_top5"]["x"])
        self.assertIsNone(check["hits"]["bank_top5_no_direct"]["x"])
        self.assertTrue(check["hits"]["product_top5"]["x"])
        self.trace["product_top5"] = [dict(self.citation, institution=BANKS[1])]
        self.assertIn("product_top5_scope", self.inspect()["leaks"])


if __name__ == "__main__":
    unittest.main()

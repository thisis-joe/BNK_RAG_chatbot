"""Replay exposed corpora for development only. No expected information enters the product."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
import os
import re
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import app
import consultation
from checks import numbers, source_match
from corpus import CORPUS, load, require


def metrics(turn, response, facts, searched, social):
    refs = [facts[key] for key in turn["evidence"]]
    citations = response["citations"]
    require(all(c["institution"] == turn["bank"] for c in citations), "bank leak")
    products = {f["product"] for f in refs}
    cited = {c["productName"] for c in citations}
    doc_ids = {f["documentId"] for f in refs}
    matches = [any(source_match(c, f) for c in citations) for f in refs]
    extra = {c["documentId"] for c in citations} - doc_ids
    missed = sum(not numbers(n) <= numbers(response["answer"]) for n in turn["numbers"])
    return dict(turns=1, references=len(refs), cited=sum(matches),
                product_covered=sum(f["product"] in cited for f in refs),
                required_turns=int(bool(refs)), all_cited=int(bool(refs) and all(matches)),
                extra_doc_turns=int(bool(extra)), other_product_turns=int(bool(cited - products)),
                exact_evidence_turns=int(bool(refs) and all(matches) and not extra),
                missing_numbers=missed, social_search=int(social and searched),
                error=int(response["status"] in ("LLM_FALLBACK", "FALLBACK")))


def ranked_metrics(turn, facts, record, banks):
    refs = [facts[k] for k in turn["evidence"]]
    require(all(banks[str(i)] == turn["bank"] for i in record.get("candidate_ids", [])), "candidate leak")
    # Count only actual search spans, never substitute rendered citations
    # or a product-only search for the requested bank-wide top five.
    hits = record.get("lexical_top5" if record.get("lexical") else "bank_top5", [])
    bypass = bool(record.get("direct") or record.get("fine"))
    if bypass:
        hits = []
    require(len(hits) <= 5 and all(h["institution"] == turn["bank"] for h in hits), "unscoped search")
    ranked = [any(source_match(item, f) for item in hits) for f in refs]
    shown = [any(source_match(item, f) for item in record.get("excerpts", [])) for f in refs]
    return dict(bank_top5=sum(ranked), ranked_not_cited=sum(a and not b for a, b in zip(ranked, shown)),
                cited_outside_top5=sum(b and not a for a, b in zip(ranked, shown)), unranked=len(refs) if not hits else 0,
                direct_refs=len(refs) if record.get("direct") else 0,
                restricted_refs=len(refs) if record.get("fine") else 0)


def replay(report=None, *, probe=None, passages=None):
    require(CORPUS in {"first", "replacement", "safety"}, "not a retired evaluation set")
    cases, facts, snapshot = load()
    docs = lru_cache(2)(app.fetch_documents)
    totals = Counter()
    groups, banks = defaultdict(Counter), defaultdict(Counter)
    for case in cases:
        sid, token = None, ""
        for n, t in enumerate(case["turns"], 1):
            if t["action"] == "fault":
                continue
            if not sid or t["action"] in ("new", "switch"):
                sid, token = str(uuid4()), ""
            request = SimpleNamespace(question=t["question"], bank=t["bank"], sessionId=sid, tabState=token)
            searched = False

            def fetch(bank):
                nonlocal searched
                searched = True
                require(bank == t["bank"], "other bank lookup")
                return docs(bank)

            record = dict(ms={}, calls=[])
            if probe:
                marker = probe.trace.set(record)
            try:
                result = consultation.handle(request, fetch, app.lookup_conditions, app.clauses.answer, app.requested_banks)
            finally:
                if probe:
                    probe.trace.reset(marker)
            if passages:
                citations = []
                for c in result["citations"]:
                    page = re.search(r" p(\d+)-\d+$", c["title"])
                    require(page, "missing source page")
                    citations.append(dict(c, title=c["title"] + f" · {page[1]}쪽"))
                print(json.dumps(dict(bank=t["bank"], citations=citations), ensure_ascii=False), file=passages)
            token = result.pop("tabState")
            if result["status"] == "RESET":
                sid = None
            entry = metrics(t, result, facts, searched, case["group"] == "talk")
            if probe:
                entry.update(ranked_metrics(t, facts, record, snapshot["banks"]))
            for aggregate in (totals, groups[case["group"]], banks[t["bank"]]):
                aggregate.update(entry)
            if report:
                row = dict(id=case["id"], turn=n, status=result["status"], answer=result["answer"],
                           citations=[c["documentId"] for c in result["citations"]], **entry)
                print(json.dumps(row, ensure_ascii=False), file=report)
    return dict(corpus=CORPUS, model=False, totals=totals, banks=banks, groups=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, help="Optional private per-turn output, must not exist")
    parser.add_argument("--measure", action="store_true", help="Track actual retrieval and compare excerpts to local PDFs")
    args = parser.parse_args()
    os.umask(0o077)
    with (patch.dict(os.environ, RAG_REALIZE="0"), patch.object(consultation, "classify", return_value=[]),
          patch("discovery.unclear", return_value="other"), patch("continuation.infer_move", return_value="unknown")):
        from contextlib import ExitStack
        with ExitStack() as stack:
            stream = stack.enter_context(args.report.open("x")) if args.report else None
            if args.measure:
                import eval_server
                from verify_citations import verify
                path = Path(stack.enter_context(TemporaryDirectory())) / "quotes.jsonl"
                with path.open("x") as quotes:
                    data = replay(stream, probe=eval_server, passages=quotes)
                data["direct_rows"] = os.getenv("RAG_DIRECT_ROWS", "1") == "1"
                data["pdf"] = verify(path, json.loads(Path("docs/results/08/snapshot.json").read_text()),
                                     Path("data/raw/bnk"))
                require(not data["pdf"]["errors"], "PDF mismatch")
            else:
                data = replay(stream)
        print(json.dumps(data, ensure_ascii=False, indent=2))

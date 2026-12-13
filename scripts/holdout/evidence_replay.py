"""Replay exposed corpora for development only. No expected information enters the product."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
import os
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


def replay(report=None):
    require(CORPUS in {"first", "replacement", "safety"}, "not a retired evaluation set")
    cases, facts, _ = load()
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

            result = consultation.handle(request, fetch, app.lookup_conditions, app.clauses.answer, app.requested_banks)
            token = result.pop("tabState")
            if result["status"] == "RESET":
                sid = None
            entry = metrics(t, result, facts, searched, case["group"] == "talk")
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
    args = parser.parse_args()
    os.umask(0o077)
    with (patch.dict(os.environ, RAG_REALIZE="0"), patch.object(consultation, "classify", return_value=[]),
          patch("discovery.unclear", return_value="other"), patch("continuation.infer_move", return_value="unknown")):
        if args.report:
            with args.report.open("x") as stream:
                data = replay(stream)
        else:
            data = replay()
        print(json.dumps(data, ensure_ascii=False, indent=2))

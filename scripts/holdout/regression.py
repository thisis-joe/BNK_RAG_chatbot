"""Replay the exposed second set without the LLM. This is not a release score."""
from collections import Counter
from functools import lru_cache
import json
import os
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import app
import consultation
from checks import source_match
from corpus import CORPUS, load, require


def replay():
    require(CORPUS == "replacement", "only exposed replacement cases may be replayed")
    cases, facts, _ = load()
    documents = lru_cache(maxsize=2)(app.fetch_documents)
    totals, observations = Counter(), {}
    for case in cases:
        session = None
        for n, turn in enumerate(case["turns"], 1):
            if turn["action"] == "fault":
                continue
            if not session or turn["action"] in ("switch", "new"):
                session = str(uuid4())
            request = SimpleNamespace(sessionId=session, bank=turn["bank"], question=turn["question"])
            with patch.object(app, "fetch_documents", wraps=documents) as fetch:
                reply = consultation.handle(request, fetch, app.lookup_conditions, app.clauses.answer, app.requested_banks)
            citations = reply["citations"]
            ids = list(dict.fromkeys(c["documentId"] for c in citations))
            expected = turn["evidence"]
            found = sum(any(source_match(c, facts[k]) for c in citations) for k in expected)
            totals.update(turns=1, needed=len(expected), found=found,
                          social_search=int(case["group"] == "talk" and fetch.called))
            observations[case["id"], n] = dict(status=reply["status"], docs=ids, needed=len(expected), found=found)
    checks = {}
    # Document identity, order, or an explicit clarification. No semantic pass.
    for case, turn, ids in [
        ("R08-B-compare-03", 1, [717, 708]), ("R08-B-compare-03", 2, [717, 708]),
        ("R08-B-compare-03", 3, []), ("R08-K-compare-03", 1, [1390, 1462]),
        ("R08-K-compare-03", 4, [1390, 1462]), ("R08-B-revise-02", 2, [708]),
        ("R08-B-revise-02", 3, [708]), ("R08-K-revise-06", 1, [1365, 1367]),
        ("R08-B-limits-08", 1, []), ("R08-B-revise-10", 1, [1255]),
    ]:
        entry = observations[case, turn]
        label = f"{case}/{turn}"
        require(entry["docs"] == ids, label)
        if ids:
            require(entry["found"] == entry["needed"], label)
        else:
            require(entry["status"] == "CLARIFY", label)
        checks[label] = entry
    return dict(corpus=CORPUS, llm=False, totals=totals, checks=checks)


if __name__ == "__main__":
    with (patch.dict(os.environ, RAG_REALIZE="0"), patch.object(consultation, "classify", return_value=[]),
          patch("discovery.unclear", return_value="other"), patch("continuation.infer_move", return_value="unknown")):
        print(json.dumps(replay(), ensure_ascii=False, indent=2))

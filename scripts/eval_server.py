"""Local synthetic test server only. Never attach to a public listener."""
import functools
import hashlib
import json
import os
from pathlib import Path
import time
from contextvars import ContextVar

import uvicorn
import app
import local_models
import consultation
import grounded
import fine_passages
import evidence_search
import clauses
import clause_index

trace = ContextVar("trace", default=None)


def passages(rows):
    return [dict(documentId=int(s.row.id), institution=s.row.institution, snippet=s.text,
                 start=s.start, end=s.end, topic=row.topic)
            for row in rows for s in row.spans]


def measured_rank(catalog, names, fields):
    rows = list(clause_index.rank(catalog, names, fields))
    record = trace.get()
    if record is not None:
        record["bank_top5"] = passages(rows[:5])[:5]
        record["candidate_ids"] = list(dict.fromkeys(int(s.row.id) for row in rows for s in row.spans))
        record["query_products"], record["query_topics"] = names, fields
    return rows


clauses.rank = measured_rank


def measure(module, name):
    original = getattr(module, name)

    @functools.wraps(original)
    def timed(*args, **kwargs):
        record = trace.get()
        if record is None:
            return original(*args, **kwargs)
        start = time.perf_counter()
        try:
            result = original(*args, **kwargs)
            if name == "handle":
                record["excerpts"] = [dict(documentId=c["documentId"], institution=c["institution"],
                                            snippet=c["snippet"]) for c in result["citations"]]
                record["status"] = result["status"]
            if name == "find" and result:
                record["fine"] = True
                record["product_top5"] = passages(result)[:5]
                record["candidate_ids"] = list(dict.fromkeys(int(s.row.id) for row in result for s in row.spans))
                record["query_products"], record["query_topics"] = [args[2]], [result[0].topic]
            if name == "search" and result:
                rows = [hit.entry.clause for hit in result]
                record["lexical_top5"] = passages(rows[:5])[:5]
                ids = record.setdefault("candidate_ids", [])
                record["candidate_ids"] = list(dict.fromkeys(ids + [int(s.row.id) for row in rows for s in row.spans]))
            if name == "related" and result:
                record["lexical"] = True
                record["query_products"] = [result.product]
                record["query_topics"] = [result.topic]
            if name == "answer":
                record.update(products=args[2], topics=args[3], slots=args[4])
            if name == "generate":
                record["generated"] = result is not None
            if name == "lookup_conditions":
                record["direct"] = bool(result)
                if result:
                    record["candidate_ids"] = [int(i) for i in args[1].id]
            if name == "save":
                record["state"] = {k: vars(v) for k, v in args[0].facts.items()}
                if record.get("direct"):
                    record["query_products"], record["query_topics"] = args[2], args[3]
            if name == "complete":
                record["calls"].append(list(args[3]["properties"]))
                record.setdefault("raw_outputs", []).append(result)
            if name in ("plan_search", "retrieve_documents"):
                for key in ("plan", "retrieval", "contexts"):
                    if key in result:
                        record[key] = result[key]
            if name == "fetch_documents":
                record["banks"] = sorted(result.institution.unique()) if not result.empty else []
            return result
        finally:
            record["ms"][name] = record["ms"].get(name, 0) + round(1000 * (time.perf_counter() - start))
    setattr(module, name, timed)


for step in ("load_documents", "fetch_documents", "plan_search", "retrieve_documents", "generate_answer"):
    measure(app, step)
measure(local_models, "complete")
measure(local_models, "_model")
measure(consultation, "handle")
measure(consultation, "classify")
measure(consultation, "save")
measure(grounded, "generate")
measure(fine_passages, "find")
measure(evidence_search, "search")
measure(evidence_search, "related")
measure(clauses, "answer")
measure(app, "lookup_conditions")
app.compiled_graph = app.build_langgraph()
server = app.app


def fingerprint(session, question):
    return hashlib.sha256(f"{session or ''}\n{question}".encode()).hexdigest()


@server.middleware("http")
async def log_test_request(request, call_next):
    if request.url.path != "/ask":
        return await call_next(request)
    data = await request.json()
    record = dict(key=fingerprint(data.get("sessionId"), data["question"]), bank=data["bank"], ms={}, calls=[])
    token = trace.set(record)
    try:
        return await call_next(request)
    finally:
        trace.reset(token)
        with Path(os.environ["EVAL_TRACE"]).open("a") as out:
            print(json.dumps(record, ensure_ascii=False), file=out)


if __name__ == "__main__":
    assert os.environ["BNK_SYNC_ENABLED"] == "false"
    if os.getenv("EVAL_GGUF"):
        # Keep the product default immutable. Only the isolated evaluation
        # process accepts the additional hash-pinned candidate.
        from download_dialog_models import verify
        from llama_cpp import Llama
        path = local_models.MODELS / "08-qwen8b.gguf"
        verify(path, "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785")
        @functools.lru_cache(maxsize=1)
        def candidate():
            return Llama(model_path=str(path), n_ctx=6144, n_threads=4,
                         n_threads_batch=6, n_gpu_layers=0, verbose=False)
        local_models._model = candidate
    if os.getenv("EVAL_PROBES"):
        import model_probe
        model_probe.run(os.environ["EVAL_PROBES"])
    uvicorn.run(server, host="127.0.0.1", port=int(os.getenv("EVAL_PORT", "18182")))

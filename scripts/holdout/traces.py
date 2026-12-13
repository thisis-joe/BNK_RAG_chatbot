"""Join synthetic turn observations to one frozen run. No expected answers used for ranking."""
import argparse
from collections import defaultdict, deque
import hashlib
import json
from pathlib import Path

import app
import clause_index
from corpus import load, require


def brief(c):
    return dict(documentId=c["documentId"], institution=c["institution"], snippet=c["snippet"])


def top(catalog, names, fields):
    passages = []
    for clause in clause_index.rank(catalog, names, fields):
        for span in clause.spans:
            passages.append(brief(span.citation()))
            if len(passages) == 5:
                return passages
    return passages


def join(folder, log):
    cases, _, snapshot = load()
    questions = {(case["id"], n): t["question"] for case in cases for n, t in enumerate(case["turns"], 1)}
    observations = defaultdict(deque)
    for line in log.read_text().splitlines():
        row = json.loads(line)
        observations[row["key"]].append(row)
    catalogs = {}
    with (folder / "trace.jsonl").open("w") as out:
        for line in (folder / "results.jsonl").read_text().splitlines():
            row = json.loads(line)
            question = questions[row["id"], row["turn"]]
            key = hashlib.sha256(f"{row['sessionId']}\n{question}".encode()).hexdigest()
            response = row.get("response", {})
            bank = row["bank"]
            status = response.get("status")
            product_top5 = None
            if observations[key]:
                obs = observations[key].popleft()
                require(obs["bank"] == bank, "trace bank mismatch")
                stages = obs["ms"]
                calls = len(obs["calls"])
                search = int("fetch_documents" in stages)
                route = "generated" if obs.get("generated") else "rule"
                if status in ("FALLBACK", "LLM_FALLBACK"):
                    route = "fallback"
                candidates = [dict(documentId=i, institution=snapshot["banks"].get(str(i)))
                              for i in obs.get("candidate_ids", [])]
                excerpts = obs.get("excerpts", [])
                names, fields = obs.get("query_products", []), obs.get("query_topics", [])
                if bank not in catalogs:
                    catalogs[bank] = clause_index.index(bank, app.fetch_documents(bank))
                # Independent no-direct retrieval replay on the same interpreted
                # query. Do not use final citations or the expected document IDs.
                replay = top(catalogs[bank], names, fields) if names and fields else []
                ranked = obs.get("bank_top5", [])
                if obs.get("fine"):
                    # Older logs labeled product-restricted hits as bank-wide.
                    product_top5 = obs.get("product_top5", ranked)
                    ranked = replay = None
                if obs.get("lexical"):
                    # The no-direct path uses the same bank-wide lexical query.
                    # Replaying a structured topic probe here changes the query.
                    ranked = replay = obs.get("lexical_top5", [])
                if obs.get("direct"):
                    # The rule bypasses ranking. Run the bank-wide probe for D.
                    ranked = top(catalogs[bank], names, fields)
            elif status == "DIRECT" or (row["action"] == "fault" and status == "FALLBACK"):
                # These two controlled Spring branches make no document search.
                route = "rule" if status == "DIRECT" else "fallback"
                stages = {"spring": row["ms"]}
                search = calls = 0
                candidates, excerpts, ranked, replay = [], [], [], []
            else:
                continue
            print(json.dumps(dict(id=row["id"], turn=row["turn"], bank=bank, sessionId=row["sessionId"],
                                  route=route, stage_ms=stages, llm_calls=calls, search_calls=search,
                                  candidates=candidates, excerpts=excerpts, bank_top5=ranked,
                                  bank_top5_no_direct=replay, product_top5=product_top5), ensure_ascii=False), file=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    join(args.folder, args.log)

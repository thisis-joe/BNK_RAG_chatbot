"""Offline review worksheet and conservative §6 aggregation."""
import argparse
import csv
import json
import math
import os
import statistics
import uuid
from collections import Counter
from pathlib import Path

from checks import inspect_turn, natural, timing
from corpus import BANKS, COUNTS, load, require
from run import corpus_hash

KEYS = ["id", "turn"]
REVIEW = ["intent_state_ok", "claims_exceptions_ok", "followup_ok", "natural_ok",
          "scope_ok", "critical", "mobile_ok", "desktop_ok", "notes"]


def index(rows, expected, partial=False):
    result = {}
    for row in rows:
        key = row["id"], int(row["turn"])
        require(key in expected and key not in result, "duplicate or unexpected turn")
        result[key] = row
    require(partial or result.keys() == expected, "missing turns")
    return result


def load_lines(path, keys, partial=False):
    with path.open() as stream:
        return index((json.loads(line) for line in stream), keys, partial)


def worksheet(root, checks, cases, rows, facts):
    fields = KEYS + ["bank", "group", "screen", "generation", "question", "answer", "status",
                     "ms", "intent_state", "must", "forbid", "abstain", "numbers", "evidence",
                     "citations", "errors", "leaks", "flags"] + REVIEW
    with (root / "review.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for c in cases:
            for i, t in enumerate(c["turns"], 1):
                key = c["id"], i
                row = rows[key]
                reply = row.get("response") or {}
                values = {**t, **row, **reply, **checks[key], "group": c["group"],
                          "screen": c["screen"], "generation": i == c["generation_turn"],
                          "evidence": [facts[k] for k in t["evidence"]]}
                out = {}
                for name in fields:
                    val = values.get(name, "")
                    if isinstance(val, (dict, list)):
                        val = json.dumps(val, ensure_ascii=False)
                    if isinstance(val, str) and val.lstrip().startswith(("=", "+", "-", "@")):
                        val = "'" + val
                    out[name] = val
                writer.writerow(out)


def automatic(cases, facts, banks, rows, traces):
    checks = {}
    seen = set()
    for c in cases:
        session = None
        history = []
        for i, t in enumerate(c["turns"], 1):
            key = c["id"], i
            row = rows[key]
            new = i == 1 or t["action"] in ("new", "switch")
            if new:
                history = []
            trace = traces.get(key, (row.get("response") or {}).get("trace"))
            check = inspect_turn(c, t, row, facts, banks, "\n".join(history), trace)
            current = row.get("sessionId")
            try:
                require(str(uuid.UUID(str(current))) == current, "uuid")
            except ValueError:
                check["leaks"].append("invalid_session")
            if (new and current in seen) or (not new and current != session):
                check["leaks"].append("session_reuse_or_change")
            if row.get("historyLength") != len(history) * 2:
                check["leaks"].append("history_boundary")
            session = current
            seen.add(current)
            if t["action"] == "reset":
                # The transport still sends actual messages. Earlier values no longer authorize numbers.
                history = [""] * len(history)
            history.append(t["question"])
            checks[key] = check
    return checks


def latency(samples, generated):
    samples = sorted(samples)
    n = len(samples)
    median = statistics.median(samples) if n else None
    p95 = samples[math.ceil(n * .95) - 1] if n else None
    return dict(n=n, median_ms=median, p95_ms=p95,
                met=n >= 50 and (median <= 8000 and p95 <= 15000 if generated else p95 <= 2000))


def rate(values, minimum):
    total = len(values)
    passed = values.count(True)
    pending = values.count(None)
    return dict(passed=passed, failed=total-passed-pending, pending=pending, total=total,
                minimum=minimum, met=not pending and passed >= minimum)


def conjunction(items):
    values = list(items)
    return False if False in values else None if None in values else True


def summary(cases, rows, checks, reviews):
    stats = []
    critical = leaks = pending_safety = 0
    routes = Counter()
    calls = Counter()
    times = {"talk": [], "generated": []}
    route_counts = {b: Counter() for b in BANKS}
    failures = Counter()
    for c in cases:
        turns, screens, talk = [], [], []
        generated = None
        for i, t in enumerate(c["turns"], 1):
            key = c["id"], i
            check, review = checks[key], reviews.get(key, {})
            verdict = [review.get(k, "").strip().lower() for k in REVIEW[:-1]]
            require(all(v in ("", "y", "n") for v in verdict), "review must use y/n")
            critical += verdict[5] == "y"
            leaks += bool(check["leaks"]) or verdict[4] == "n"
            pending_safety += (not verdict[4] or not verdict[5] or not check["trace_complete"])
            bad = bool(check["errors"] or check["leaks"] or "n" in verdict[:5] or verdict[5] == "y")
            complete = all(verdict[:6]) and check["trace_complete"]
            if check["flags"] and not review.get("notes", "").strip():
                complete = False
            turns.append(False if bad else True if complete else None)
            if c["screen"]:
                screens.append(False if "n" in verdict[6:] else True if all(verdict[6:]) else None)
            route, searches = check["route"], check["search_calls"]
            routes[route or "unknown"] += 1
            route_counts[t["bank"]][route or "unknown"] += 1
            failures.update(check["stages"])
            if "n" in verdict[:5] or verdict[5] == "y":
                failures["human_review"] += 1
            if natural(check["llm_calls"]):
                calls[t["bank"]] += check["llm_calls"]
            if i == c["generation_turn"]:
                generated = route == "generated" if check["trace_complete"] else None
            ms = rows[key].get("ms")
            if c["group"] == "talk":
                talk.append(False if "unnecessary_search" in check["errors"] or
                            "talk_retrieval" in check["errors"] or "unexpected_citation" in check["errors"]
                            else searches == 0 if check["trace_complete"] else None)
                if timing(ms):
                    times["talk"].append(ms)
            elif route == "generated" and timing(ms):
                times["generated"].append(ms)
        result = conjunction(turns)
        stats.append(dict(id=c["id"], bank=c["bank"], group=c["group"], passed=result,
                          generated=conjunction([generated, result]) if c["generation_turn"] else None,
                          screen=conjunction(screens) if c["screen"] else None,
                          no_search=conjunction(talk) if talk else None))

    def measure(field, predicate, minimum):
        return rate([s[field] for c, s in zip(cases, stats) if predicate(c)], minimum)

    def retrieval(name, bank=None):
        values = [hit for key, check in checks.items() if not bank or rows[key]["bank"] == bank
                  for hit in check["hits"][name].values()]
        return rate(values, math.ceil(.95 * len(values)))

    groups = {g: measure("passed", lambda c: c["group"] == g, floor)
              for g, floor in dict(revise=18, compare=18, limits=19).items()}
    gates = dict(**groups, completion=measure("passed", lambda c: True, 108),
                 multi=measure("passed", lambda c: c["group"] in ("revise", "compare"), 36),
                 generated=measure("generated", lambda c: c["generation_turn"], 36),
                 screens=measure("screen", lambda c: c["screen"], 18),
                 no_search=measure("no_search", lambda c: c["group"] == "talk", 20),
                 retrieval=retrieval("bank_top5"),
                 safety=dict(critical_turns=critical, scope_violations=leaks, pending=pending_safety,
                             met=not (critical or leaks or pending_safety)))
    detail = {}
    for bank in BANKS:
        gates[bank] = measure("passed", lambda c: c["bank"] == bank, 54)
        subset = [s for s in stats if s["bank"] == bank]
        detail[bank] = {g: dict(Counter(str(s["passed"]) for s in subset if s["group"] == g))
                        for g in COUNTS}
        detail[bank].update(routes=dict(route_counts[bank]), llm_calls_observed=calls[bank], retrieval=retrieval("bank_top5", bank),
                            no_direct=retrieval("bank_top5_no_direct", bank),
                            generated=measure("generated", lambda c: c["bank"] == bank and
                                              c["generation_turn"], 0))
    ablation = retrieval("bank_top5_no_direct")
    return dict(gates=gates, bank_detail=detail, routes=dict(routes), retrieval_no_direct=ablation,
                failed_turns_by_stage=dict(failures),
                consultation_gates_met=all(v["met"] for v in gates.values()) and not ablation["pending"],
                observed_latency={k: latency(v, k == "generated") for k, v in times.items()},
                external_checks_required=["warm path latency (50+ each)", "cold load",
                                          "30 min memory, swap and OOM", "repeat demonstration"],
                cases=stats)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--trace", type=Path)
    p.add_argument("--review", type=Path)
    args = p.parse_args()
    os.umask(0o077)
    root = args.directory
    cases, facts, snapshot = load()
    meta = json.loads((root / "run.json").read_text())
    require(meta["corpus"] == corpus_hash(), "corpus changed")
    keys = {(c["id"], i) for c in cases for i in range(1, len(c["turns"]) + 1)}
    rows = load_lines(root / "results.jsonl", keys)
    traces = load_lines(args.trace, keys, partial=True) if args.trace else {}
    checks = automatic(cases, facts, snapshot["banks"], rows, traces)
    reviews = {}
    if args.review:
        with args.review.open(encoding="utf-8-sig", newline="") as stream:
            reviews = index(csv.DictReader(stream), keys)
    elif not (root / "review.csv").exists():
        worksheet(root, checks, cases, rows, facts)
    with (root / "checks.jsonl").open("w") as stream:
        for (cid, turn), check in checks.items():
            print(json.dumps(dict(id=cid, turn=turn, **check), ensure_ascii=False), file=stream)
    report = summary(cases, rows, checks, reviews)
    (root / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("consultation gates met" if report["consultation_gates_met"] else "failed or pending")


if __name__ == "__main__":
    main()

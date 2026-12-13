"""Replay the public development dialogues. Keep secrets, private questions and scores out."""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path

from measurements import distribution
from replay_ui import build, lines
from visitor_dialog import FLOWS


def report(source, output, revision):
    groups, stages, cases = [], defaultdict(list), defaultdict(list)
    for record in lines(source):
        if {"tabState", "sessionId", "history"} & record.keys():
            raise ValueError("unexpected session material")
        cases[record["case"]].append(record)
        stages[record["case"].split("-")[0]].append(record)
    if len(cases) != 2 * sum(map(len, FLOWS.values())):
        raise ValueError("incomplete development run")
    for case, records in cases.items():
        section, index, start = case.split("-")
        label, *prompts = FLOWS[section][int(index)-1]
        if [r["turn"] for r in records] != [i for i,q in enumerate(prompts,1) if q != "@switch"]:
            raise ValueError("missing turn")
        if any(r["name"] != label or any(c["institution"] != r["bank"] for c in r["citations"]) for r in records):
            raise ValueError("label or bank mismatch")
        # Show all turns, including both sides of a reset, in distinct frames.
        current, part = [], 1
        for r in records:
            if current and (r["bank"] != current[-1]["bank"] or current[-1]["status"] == "RESET"):
                part += 1
                current = []
            if not current:
                groups.append(("current", f"{case} · {label} · {r['bank']} ({part})", current))
            current.append(r)
    def measure(rows):
        return dict(turns=len(rows), statuses=Counter(r["status"] for r in rows),
                    cited_turns=sum(bool(r["citations"]) for r in rows),
                    repeated_table=sum(a["case"] == b["case"] and a["answer"] == b["answer"] and
                                       "|---|" in a["answer"] for a,b in zip(rows, rows[1:])),
                    asks_for_product=sum(r["answer"].startswith("어떤 상품의 조건을 확인할까요") for r in rows),
                    asks_for_condition=sum(r["answer"].startswith("어떤 조건을 확인할까요") for r in rows),
                    elapsed_ms=distribution(r["ms"] for r in rows))
    build(groups, output, revision)
    return dict(revision=revision, cases=len(cases), panels=len(groups), total=measure(lines(source)),
                groups={k:measure(v) for k,v in stages.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    print(json.dumps(report(args.source, args.output, args.revision), ensure_ascii=False, indent=2))

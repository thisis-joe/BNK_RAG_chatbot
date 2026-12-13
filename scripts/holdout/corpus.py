"""Frozen test input. No imports from the product."""
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if os.getenv("BNK_EVAL_CORPUS", "first") == "replacement":
    ROOT = ROOT / "replacement"
elif os.getenv("BNK_EVAL_CORPUS", "first") != "first":
    raise ValueError("unknown corpus")
BANKS = ("BNK부산은행", "BNK경남은행")
COUNTS = dict(talk=10, revise=10, terms=12, compare=10, limits=10, isolation=8)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(s):
    return re.sub(r"\s+", "", s)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def load():
    cases = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    facts = json.loads((ROOT / "evidence.json").read_text())
    catalogue = json.loads((ROOT / "snapshot.json").read_text())
    for key in ("id", "family"):
        require(len({c[key] for c in cases}) == 120 == len(cases), key)
    used = set()
    for bank in BANKS:
        subset = [c for c in cases if c["bank"] == bank]
        require(Counter(c["group"] for c in subset) == COUNTS, "split")
        require(sum(c["screen"] for c in subset) == 10, "screens")
        require(sum(bool(c["generation_turn"]) for c in subset) == 20, "generation")
        products = set()
        fixed = 0
        for c in subset:
            turns = c["turns"]
            label = c["id"]
            target = c["generation_turn"]
            if c["group"] in ("revise", "compare"):
                require(3 <= len(turns) <= 6 and 1 <= target <= len(turns), label)
                require(turns[target - 1]["evidence"], label)
            if c["group"] == "compare":
                require(any(len({facts[k]["product"] for k in t["evidence"]}) == 2
                            for t in turns), label)
            if c["group"] == "talk":
                require(not any(t["evidence"] for t in turns), label)
            if c["group"] == "limits":
                require(all(t["abstain"] for t in turns), label)
            require(turns[-1]["bank"] == bank, label)
            case_products = set()
            for i, t in enumerate(turns):
                require(all(t[k] for k in ("question", "intent_state", "must", "forbid")), label)
                require(t["action"] in ("ask", "switch", "reset", "new", "fault"), label)
                require((i > 0 and t["bank"] != turns[i-1]["bank"]) == (t["action"] == "switch"), label)
                for key in t["evidence"]:
                    f = facts[key]
                    require(f["bank"] == t["bank"] == catalogue["banks"][str(f["documentId"])], label)
                    case_products.add(f["product"])
                    used.add(key)
            fixed += "정기예금" in case_products
            products.update(p for p in case_products if any(
                f["bank"] == bank and f["product"] == p for f in facts.values()))
        require(fixed <= 10 and len(products) >= 10, "products")
    require(used == set(facts), "unreferenced evidence")
    return cases, facts, catalogue


def snapshot(rows):
    return dict(banks={str(row[0]): row[1] for row in rows},
                sha256=digest(json.dumps(rows, ensure_ascii=False).encode()))


def verify(raw):
    import pymysql
    import fitz

    cases, facts, catalogue = load()
    with pymysql.connect(host="127.0.0.1", port=int(os.getenv("DB_PORT", "3306")), database="finance_rag",
                         user=os.getenv("DB_USERNAME", "finance"),
                         password=os.getenv("DB_PASSWORD", "finance"),
                         charset="utf8mb4") as db, db.cursor() as cursor:
        cursor.execute("SELECT id,institution,product_name,title,content FROM financial_documents "
                       "WHERE source='BNK 예적금 공시 PDF' AND institution IN (%s,%s) ORDER BY id", BANKS)
        rows = cursor.fetchall()
    require(snapshot(rows) == catalogue, "active catalogue changed")
    docs = {i: (b, n, title, body) for i, b, n, title, body in rows}
    pages = {}
    for f in facts.values():
        b, n, title, body = docs[f["documentId"]]
        h, page = f["sha256"], f["page"]
        require((b, n, title) == (f["bank"], f["product"], f["title"]), "metadata")
        require(f"[SHA256] {h}\n" in body and f"[페이지] {page}\n" in body, "location")
        if (h, page) not in pages:
            data = (raw / "bnk" / (h + ".pdf")).read_bytes()
            require(digest(data) == h, "file changed")
            with fitz.open(stream=data, filetype="pdf") as doc:
                pages[h, page] = compact(doc[page-1].get_text())
        require(f["quote"] in compact(body.split("\n\n", 1)[1])
                and f["quote"] in pages[h, page], "clause mismatch")
    print(f"verified {len(cases)} cases, {len(facts)} clauses, {len(pages)} pages")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", type=Path, required=True)
    verify(parser.parse_args().raw)

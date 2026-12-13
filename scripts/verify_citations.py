"""Verify every returned passage against the frozen PDF, including off-target citations."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import fitz


def normalize(value):
    return "".join(value.split())


def verify(source, snapshot, raw):
    references = {}
    for bank, versions in snapshot["catalog"].items():
        for digest, rows in versions.items():
            if not re.fullmatch("[a-f0-9]{64}", digest):
                raise ValueError("invalid hash")
            for doc_id, title, _ in rows:
                if doc_id in references:
                    raise ValueError("duplicate document ID")
                page = re.search(r" p(\d+)-\d+$", title)
                references[doc_id] = (bank, digest, int(page[1]) if page else None)
    cache, errors = {}, []
    banks = Counter()
    downloads = 0
    for n, line in enumerate(source.read_text().splitlines(), 1):
        data = json.loads(line)
        result = data.get("response", data) or {}
        for item in result.get("citations") or []:
            doc_id = item.get("documentId")
            banks[data["bank"]] += 1

            def error(label):
                errors.append({"row": n, "error": label})

            if doc_id not in references:
                error("unknown_id")
                continue
            bank, digest, page = references[doc_id]
            if item.get("institution") != bank or data["bank"] != bank:
                error("bank")
            if not page or not item["title"].endswith(f" · {page}쪽"):
                error("page")
                continue
            if "response" in data:
                downloads += 1
                if data.get("downloads", {}).get(str(doc_id)) != digest:
                    error("download")
            if (digest, page) not in cache:
                content = (raw / (digest + ".pdf")).read_bytes()
                if hashlib.sha256(content).hexdigest() != digest:
                    raise ValueError("source PDF checksum mismatch")
                with fitz.open(stream=content, filetype="pdf") as doc:
                    cache[digest, page] = normalize(doc[page-1].get_text())
            passages = [normalize(s) for s in item["snippet"].splitlines() if s.strip()]
            if not passages or any(p not in cache[digest, page] for p in passages):
                error("quotation")
    return dict(citations=sum(banks.values()), banks=banks, download_checks=downloads,
                pdfs=len({key[0] for key in cache}), pages=len(cache), errors=errors)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, nargs="+")
    parser.add_argument("--snapshot", type=Path, default=Path("docs/results/08/snapshot.json"))
    parser.add_argument("--raw", type=Path, default=Path("data/raw/bnk"))
    args = parser.parse_args()
    snapshot = json.loads(args.snapshot.read_text())
    results = {str(path): verify(path, snapshot, args.raw) for path in args.sources}
    print(json.dumps(results, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(r['errors'] for r in results.values())))

"""Single-pass Spring client. No API retries, redirects, proxies or history lookups."""
import argparse
import json
import math
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from corpus import ROOT, digest, load, require, verify


def local_url(value):
    url = urlsplit(value)
    if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None or url.path != "/api/ask" or url.query or url.fragment
            or not url.port):
        raise argparse.ArgumentTypeError("use http://127.0.0.1:PORT/api/ask")
    return value


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def transport(timeout):
    client = build_opener(ProxyHandler({}), NoRedirect())

    def fetch(url, payload=None):
        req = Request(url)
        if payload is not None:
            req.data = json.dumps(payload, ensure_ascii=False).encode()
            req.add_header("Content-Type", "application/json")
        with client.open(req, timeout=timeout) as r:
            require(r.status == 200, "HTTP status")
            if payload is None:
                require(r.headers.get_content_type() == "application/pdf", "PDF")
            return r.read()
    return fetch


def failure(exc):
    return type(exc).__name__ + str(getattr(exc, "code", ""))


def replay(case, url, fault_url, fetch):
    history = []
    session = str(uuid.uuid4())
    broken = False
    for index, t in enumerate(case["turns"], 1):
        if t["action"] in ("new", "switch"):
            history = []
            session = str(uuid.uuid4())
            broken = False
        endpoint = fault_url if t["action"] == "fault" else url
        row = dict(id=case["id"], turn=index, bank=t["bank"], action=t["action"],
                   sessionId=session, historyLength=len(history), downloads={},
                   started=datetime.now(timezone.utc).isoformat())
        if broken or not endpoint:
            row["error"] = "missing_history" if broken else "missing_fault_url"
            yield row
            continue
        payload = dict(bank=t["bank"], question=t["question"], history=history, sessionId=session)
        start = time.monotonic()
        try:
            try:
                data = fetch(endpoint, payload)
            finally:
                row["ms"] = (time.monotonic() - start) * 1000
            reply = json.loads(data)
            require(isinstance(reply, dict), "response")
            row["response"] = {k: reply.get(k) for k in ("answer", "status", "citations", "trace")}
            if "question" in reply and reply["question"] != t["question"]:
                row["error"] = "question_mismatch"
            answer = reply["answer"]
            require(isinstance(answer, str) and answer.strip(), "empty")
            history = (history + [dict(role="user", content=t["question"]),
                                  dict(role="assistant", content=answer)])[-10:]
            for citation in reply.get("citations") or []:
                doc = citation.get("documentId")
                if type(doc) is int and doc > 0 and str(doc) not in row["downloads"]:
                    pdf_url = endpoint.removesuffix("/ask") + f"/documents/{doc}/download?" + urlencode({"bank": t["bank"]})
                    try:
                        row["downloads"][str(doc)] = digest(fetch(pdf_url))
                    except Exception as exc:
                        row["downloads"][str(doc)] = failure(exc)
        except Exception as exc:
            broken = True
            row["error"] = failure(exc)
        yield row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", required=True, type=local_url)
    p.add_argument("--fault-url", type=local_url)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--raw", required=True, type=Path)
    p.add_argument("--meta", required=True, type=Path)
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--execute", action="store_true", required=True)
    args = p.parse_args()
    require(args.url != args.fault_url, "distinct fault endpoint required")
    require(math.isfinite(args.timeout) and args.timeout > 0, "timeout")
    meta = json.loads(args.meta.read_text())
    for name in ("revision", "model_sha256", "quantization", "prompt_version"):
        require(isinstance(meta.get(name), str) and meta[name].strip(), name)
    require(len(meta["model_sha256"]) == 64 and
            all(ch in "0123456789abcdef" for ch in meta["model_sha256"]), "model_sha256")
    verify(args.raw)
    cases, _, catalogue = load()
    os.umask(0o077)
    args.out.mkdir(parents=True, exist_ok=False)
    meta.update(url=args.url, fault_url=args.fault_url, catalogue=catalogue["sha256"],
                corpus=corpus_hash(), started=datetime.now(timezone.utc).isoformat())
    (args.out / "run.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    fetch = transport(args.timeout)
    errors = 0
    with (args.out / "results.jsonl").open("x") as stream:
        for case in cases:
            for row in replay(case, args.url, args.fault_url, fetch):
                print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                errors += int("error" in row)
    print(f"recorded {len(cases)} consultations, {errors} incomplete turns")
    if errors:
        raise SystemExit(2)


def corpus_hash():
    return digest(b"".join((ROOT / name).read_bytes()
                           for name in ("cases.jsonl", "evidence.json", "snapshot.json")))


if __name__ == "__main__":
    main()

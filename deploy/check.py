"""Smoke-test a public-profile Spring deployment with synthetic questions only."""
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

base = sys.argv[1].rstrip("/")


def request(path, payload=None, expected=200):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"User-Agent": "BNKChatbot-Deployment-Check/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(base + path, data=data, headers=headers)
    try:
        response = urlopen(req, timeout=95)
    except HTTPError as error:
        response = error
    with response:
        if response.status != expected:
            raise RuntimeError(f"{path}: expected {expected}, got {response.status}")
        return response.read(), response.headers


def check():
    if "비공식" not in request("/")[0].decode():
        raise RuntimeError("unexpected homepage")
    for path in ("/api/histories", "/api/histories/1/evidence", "/api/feedback", "/health"):
        request(path, expected=404)
    request("/api/histories/1/feedback", {}, 404)
    request("/api/ask", {"bank": "BNK부산은행", "question": "안녕"}, 400)
    print("public profile OK")
    for bank in ("BNK부산은행", "BNK경남은행"):
        payload = dict(bank=bank, sessionId=str(uuid4()), tabState="")
        for question in ("매달 40만원씩 1년", "내 조건 다시 정리해줘", "어떤 상품이 있나요?"):
            raw, headers = request("/api/ask", dict(payload, question=question))
            result = json.loads(raw)
            if result.get("historyId") is not None or "no-store" not in headers.get("Cache-Control", ""):
                raise RuntimeError("unexpected history or cache policy")
            if not result.get("tabState") or result["status"] in ("RESET", "FALLBACK", "LLM_FALLBACK"):
                raise RuntimeError(f"{bank} consultation failed ({result['status']})")
            payload["tabState"] = result["tabState"]
            if question.startswith("내 조건") and "400,000" not in result["answer"]:
                raise RuntimeError("budget lost")
        citations = result["citations"]
        if not citations or any(item["institution"] != bank for item in citations):
            raise RuntimeError("missing or cross-bank citations")
        doc = citations[0]["documentId"]
        pdf, headers = request(f"/api/documents/{doc}/download?" + urlencode({"bank": bank}))
        if headers.get_content_type() != "application/pdf" or not pdf.startswith(b"%PDF-"):
            raise RuntimeError("invalid disclosure PDF")
        print(f"{bank} follow-up OK, {len(citations)} citations, PDF {doc} OK")


if __name__ == "__main__":
    check()

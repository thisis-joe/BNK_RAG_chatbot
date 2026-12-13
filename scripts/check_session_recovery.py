"""Synthetic Spring tab checks. Keep signed state in memory and save only aggregate results."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener
from uuid import uuid4

from verify_citations import verify

BANKS = ("BNK부산은행", "BNK경남은행")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def check(port, output, extended=False):
    client = build_opener(ProxyHandler({}), NoRedirect())
    api = f"http://127.0.0.1:{port}/api"
    counts, downloaded = Counter(), {}
    failures = []

    def download(doc, bank):
        return f"{api}/documents/{doc}/download?" + urlencode({"bank": bank})

    def session(bank, label):
        sid, state, turn = str(uuid4()), "", 0

        def ask(question, *, includes=(), excludes=(), status=None, products=None):
            nonlocal sid, state, turn
            turn += 1
            counts[bank] += 1
            payload = dict(bank=bank, question=question, sessionId=sid, tabState=state)
            req = Request(api + "/ask", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
            with client.open(req, timeout=90) as response:
                result = json.load(response)
                if result.get("historyId") is not None or "no-store" not in response.headers.get("Cache-Control", ""):
                    raise ValueError("cache or history enabled")
            state = result.pop("tabState", "") or ""
            if result["status"] == "RESET":
                if state or result["citations"]:
                    raise ValueError("reused state after reset")
                sid = str(uuid4())
            elif not state or result["status"] in ("FALLBACK", "LLM_FALLBACK"):
                raise ValueError("missing state or fallback")
            answer, citations = result["answer"], result["citations"]
            if (any(v not in answer for v in includes) or any(v in answer for v in excludes)
                    or status and result["status"] != status
                    or products is not None and {c["productName"] for c in citations} != set(products)):
                failures.append((bank, label, turn))
            downloads = {}
            for c in citations:
                doc = c["documentId"]
                if type(doc) is not int or c["institution"] != bank:
                    raise ValueError("citation scope")
                if (bank, doc) not in downloaded:
                    with client.open(download(doc, bank), timeout=10) as pdf:
                        if pdf.headers.get_content_type() != "application/pdf":
                            raise ValueError("PDF expected")
                        downloaded[bank, doc] = hashlib.sha256(pdf.read()).hexdigest()
                    other = BANKS[1 - BANKS.index(bank)]
                    try:
                        with client.open(download(doc, other), timeout=10):
                            raise ValueError("foreign bank download")
                    except HTTPError as exc:
                        if exc.code != 404:
                            raise
                        exc.close()
                downloads[str(doc)] = downloaded[bank, doc]
            print(json.dumps(dict(bank=bank, response=dict(citations=citations), downloads=downloads)), file=output)
        return ask

    for bank in BANKS:
        ask = session(bank, "goal")
        ask("여행비로 1년 안에 250만원 모으려면 매달 얼마씩 넣어요?", includes=("208,334원",), products=())
        ask("매달 20만원이 한계예요", includes=("100,000원",))
        ask("목표를 360만원으로 바꿔 줘", includes=("1,200,000원",), products=())
        ask("그럼 매월 얼마씩 필요해요?", includes=("300,000원",), products=())
        ask("내 조건은?", includes=("여행 경비", "3,600,000", "200,000", "12개월"), excludes=("300,000",), products=())
        session(bank, "separate")("내 조건은?", excludes=("3,600,000", "200,000", "12개월"), products=())
        ask = session(bank, "age")
        ask("정기예금에 가입하고 싶어요", products=("정기예금",))
        ask("아직 10대예요")
        ask("만 18살인데 혼자 가도 돼요?", excludes=("10대",))
        ask("상담 내용을 지우지 마", products=(), status="DIRECT")
        ask("내가 몇 살이라고 했지?", includes=("18세",), excludes=("10대",), products=())
        ask("이전 대화는 잊고 다시 시작하자", status="RESET", products=())
        ask("내 나이 기억해?", excludes=("18세", "10대"), products=())
        ask = session(bank, "pair")
        ask("정기적금 가입기간은?", products=("정기적금",))
        ask("정기예금 가입기간은?", products=("정기예금",))
        ask("고마워요", products=())
        ask("둘 다 가입대상은요?", includes=("|조건|정기적금|정기예금|", "|가입대상|"), products=("정기예금", "정기적금"))
        ask("첫 번째 상품의 가입기간은?", products=("정기적금",))
        ask("두 번째 상품은?", products=("정기예금",))
        ask = session(bank, "late")
        ask("정기적금에 1년 가입할래요")
        ask("두 달 밀렸어요", excludes=("가입기간 ·",))
        ask("만기가 늦어지나요?", excludes=("만기후이율",))
        ask("내 조건은?", includes=("12개월",), excludes=("매달 2원",), products=())
        if extended:
            ask = session(bank, "return")
            pair = ("정기적금", "정기예금")
            heading = "|조건|정기적금|정기예금|"
            ask("정기적금과 정기예금 가입기간 비교해줘", includes=(heading,), products=pair)
            ask("정기예금의 가입대상은?", products=("정기예금",))
            ask("가입기간이랑 가입대상을 각각 알려줘", products=("정기예금",))
            ask("다시 각각 가입기간 알려줘", includes=(heading,), products=pair)
            ask = session(bank, "age_scope")
            ask("정기적금 가입대상이 궁금해요. 저는 만 21살입니다", products=("정기적금",))
            ask("만 29세 이하만 되나요?", includes=("가입대상",), products=("정기적금",))
            ask("우리 아이는 만 8살인데요. 보호자가 필요한가요?", status="INSUFFICIENT_EVIDENCE")
            ask("내 나이를 기억해?", includes=("21세",), excludes=("29세", "8세"), products=())
    return dict(turns=counts, failed_turns=failures, distinct_downloads=len(downloaded),
                cross_bank_404=len(downloaded))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--extended", action="store_true", help="Add comparison and age scope checks")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "citations.jsonl"
        with path.open("x") as stream:
            report = check(args.port, stream, args.extended)
        frozen = json.loads(Path("docs/results/08/snapshot.json").read_text())
        report["pdf"] = verify(path, frozen, Path("data/raw/bnk"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report["failed_turns"] or report["pdf"]["errors"])))

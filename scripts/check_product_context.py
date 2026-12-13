"""Public, synthetic follow-ups through the tab-only Spring path on a loopback preview."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

from verify_citations import verify


def check(port, out):
    counts = Counter()
    def session(bank):
        sid, token = str(uuid4()), ""
        def ask(question, *, product=None, include=(), exclude=(), status=None):
            nonlocal token
            payload = dict(sessionId=sid, tabState=token, bank=bank, question=question)
            request = Request(f"http://127.0.0.1:{port}/api/ask", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=120) as response:
                result = json.load(response)
                if "no-store" not in response.headers.get("Cache-Control", "") or result.get("historyId") is not None:
                    raise ValueError("history or cache enabled")
            token = result.pop("tabState", "") or ""
            counts[bank] += 1
            print(json.dumps(dict(bank=bank, **result), ensure_ascii=False), file=out, flush=True)
            if (not token or any(c["institution"] != bank for c in result["citations"])
                    or product and {c["productName"] for c in result["citations"]} != {product}
                    or any(word not in result["answer"] for word in include)
                    or any(word in result["answer"] for word in exclude)
                    or result["status"] in ("FALLBACK", "LLM_FALLBACK", "RESET")
                    or status and result["status"] != status):
                raise ValueError(f"mismatch at {bank} turn {counts[bank]}")
            return result
        return ask

    b, k = "BNK부산은행", "BNK경남은행"
    for bank in (b, k):
        ask = session(bank)
        ask("월급은 290만원이고 매달 18만원 넣으려고요", include=("180,000",))
        ask("일 년", include=("12개월",))
        ask("카드 실적은 47만원인데 우대받나요?")
        ask("아니 36만원으로 수정해줘", include=("카드 실적", "월 납입액"), status="CLARIFY")
        ask("카드 실적이요", include=("360,000",))
        ask("고마워요")
        ask("내가 말한 조건 다시 알려줘", include=("2,900,000", "180,000", "360,000", "12개월"),
            exclude=("470,000",), status="DIRECT")
        session(bank)("내가 말한 조건은?", exclude=("2,900,000", "180,000", "360,000"), status="DIRECT")

    ask = session(b)
    first = ask("반려동물 키우면 우대되는 적금 찾아줘", product="펫 적금")
    name = first["citations"][0]["productName"]
    ask("그거 자동이체 우대는?", product=name, include=("12개월", "2/3", "중도해지"))
    ask("한 달에 19만원씩 1년이면요?", product=name)
    ask("내 조건은?", include=("190,000", "12개월"))
    ask = session(k)
    ask("아파트 관리비 자동이체 혜택 있는 통장 있어?", product="행복한 아파트통장")
    ask("가입 대상은요?", product="행복한 아파트통장")
    ask("그 근거 몇 쪽이에요?", product="행복한 아파트통장", include=("쪽",))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as stream:
        counts = check(args.port, stream)
    snapshot = json.loads(Path("docs/results/08/snapshot.json").read_text())
    result = verify(args.output, snapshot, Path("data/raw/bnk"))
    print(json.dumps(dict(turns=counts, **result), ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(result["errors"])))

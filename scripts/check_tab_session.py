"""Exercise the local browser API. Print only aggregate checks, never a session or answer."""
import argparse
import json
import os
from urllib.request import Request, urlopen
from uuid import uuid4

import pymysql


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def verify(port, db):
    banks = ("BNK부산은행", "BNK경남은행")
    questions = ["상담창 수명 확인, 매달 52만원"] + ["감사합니다"] * 15 + [
        "내 조건 다시 정리해줘", "새 상담", "지금 내 조건이 뭐야?"]
    unique = sorted(set(questions))
    placeholders = ",".join(["%s"] * len(unique))

    def counts():
        with db.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM query_histories WHERE question IN ({placeholders})", unique)
            return cursor.fetchone()[0]

    def ask(bank, sid, state, question):
        data = json.dumps(dict(question=question, sessionId=sid, bank=bank, tabState=state)).encode()
        req = Request(f"http://127.0.0.1:{port}/api/ask", data=data, headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=60) as res:
            require("no-store" in res.headers.get("Cache-Control", ""), "cacheable tab response")
            result = json.load(res)
        require(result.get("historyId") is None, "history created")
        # Spring strips the token on reset. The next browser request starts with "".
        if result["status"] == "RESET":
            require(result.get("tabState") is None, "reset response included tab state")
        else:
            require(isinstance(result.get("tabState"), str) and result["tabState"], "tab state missing")
        return result

    baseline = counts()
    for bank in banks:
        sid, state = str(uuid4()), ""
        for i, question in enumerate(questions, 1):
            result = ask(bank, sid, state, question)
            state = result.get("tabState") or ""
            if i == 17:
                require("520,000" in result["answer"], "lost original budget")
                other = banks[1 - banks.index(bank)]
                for target, key in ((other, sid), (bank, str(uuid4()))):
                    rejected = ask(target, key, state, question)
                    require(rejected["status"] == "RESET" and rejected.get("tabState") is None
                            and "520,000" not in rejected["answer"], "cross-tab or bank reuse")
            if i == 18:
                require(result["status"] == "RESET" and not state, "reset failed")
                sid = str(uuid4())
            if i == 19:
                require("520,000" not in result["answer"] and result["status"] == "DIRECT", "stale budget")
    require(counts() == baseline, "synthetic question count changed in history")
    return dict(banks=len(banks), turns_per_bank=len(questions), rejected_rebindings=4,
                recalled_at_turn=17, reset_at_turn=18, history_delta=0, no_store=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18285)
    args = parser.parse_args()
    with pymysql.connect(host="127.0.0.1", port=int(os.environ["DB_PORT"]), user=os.environ["DB_USERNAME"],
                         password=os.environ["DB_PASSWORD"], database=os.getenv("DB_NAME", "finance_rag"),
                         autocommit=True) as conn:
        print(json.dumps(verify(args.port, conn), indent=2))

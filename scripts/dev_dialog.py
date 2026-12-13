"""Public development cases. Use a separate DB with public disclosures only."""
import argparse
import hashlib
import json
import time
import uuid
from urllib.request import Request, urlopen

CASES = [
    ("상품설명→가입→연령→단독개설 보류→인출", "정기예금이 뭔가요?", "정기예금에 가입하고 싶어요", "전 10대입니다",
     "네, 만 17살인데 혼자 가도 돼요?", "아 그건 됐고 중간에 조금만 꺼내면요?"),
    ("검색 없는 인사와 도움말", "안녕하세요! 어떤 도움을 받을 수 있나요?"),
    ("검색 없는 공감", "돈 모으기 너무 힘들다"),
    ("인사+중도해지", "안녕, 정기예금 중간에 깰 수 있어?"),
    ("단위 확인→조건 정정", "매달 30", "아니 20만원, 6개월만"),
    ("두 후보→순서→재설명", "정기예금과 정기적금 가입기간 비교해줘", "그거 말고 두 번째 거", "쉽게 다시 말해줘"),
    ("휴일과 예외", "정기예금 만기가 휴일이면 어떻게 되나요?"),
    ("복합 조건", "정기예금 자동재예치와 분할해지 가능한가요?"),
    ("타행 차단", "부산은행과 경남은행 금리 같이 비교해줘"),
    ("초기화→상품 재확인", "정기예금 가입금액은?", "됐어, 다시 시작하자", "그거 일부만 뺄 수 있어?"),
]


def ask(url, session, bank, question, history):
    body = json.dumps(dict(sessionId=session, bank=bank, question=question, history=history[-10:])).encode()
    start = time.perf_counter()
    with urlopen(Request(url, data=body, headers={"Content-Type": "application/json"}), timeout=180) as response:
        result = json.load(response)
    elapsed = round((time.perf_counter() - start) * 1000)
    history.extend([dict(role="user", content=question), dict(role="assistant", content=result["answer"])])
    key = hashlib.sha256(f"{session}\n{question}".encode()).hexdigest()
    return dict(key=key, bank=bank, ms=elapsed, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:18183/api/ask")
    args = parser.parse_args()
    for bank in ("BNK경남은행", "BNK부산은행"):
        for index, (expected, *turns) in enumerate(CASES, 1):
            session, history = str(uuid.uuid4()), []
            for i, question in enumerate(turns, 1):
                result = ask(args.url, session, bank, question, history)
                print(json.dumps(dict(case=f"{bank[3]}{index:02}", turn=i, expected=expected, **result),
                                 ensure_ascii=False), flush=True)
                if result["status"] == "RESET":
                    session, history = str(uuid.uuid4()), []

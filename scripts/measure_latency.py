"""Warm sequential requests, including rejected generations and faults in the raw data."""
import argparse
import json
from pathlib import Path
import uuid

from dev_dialog import ask


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:18283/api/ask")
    parser.add_argument("--trace", type=Path, required=True)
    args = parser.parse_args()
    with args.trace.open() as log:
        log.seek(0, 2)
        for label, questions, n in [
            ("talk", ["안녕", "무엇을 할 수 있어요?", "사용법 알려줘", "감사합니다"], 50),
            ("generation", ["정기예금 가입기간은?", "정기적금 가입대상은?", "정기예금 이자지급 방법은?",
                            "정기예금 가입금액 알려줘", "정기예금 6개월 기본금리 알려줘"], 100),
        ]:
            accepted = 0
            for i in range(n):
                bank = ["BNK경남은행", "BNK부산은행"][i % 2]
                result = ask(args.url, str(uuid.uuid4()), bank, questions[(i//2) % len(questions)], [])
                obs = next((o for o in map(json.loads, log) if o["key"] == result["key"]), None)
                if not obs:
                    raise ValueError("missing trace")
                accepted += int(obs.get("generated", False) and result["status"] == "OK")
                print(json.dumps(dict(path=label, **result, stages=obs["ms"], calls=obs["calls"],
                                      generated=obs.get("generated", False)), ensure_ascii=False), flush=True)
                if accepted == 50:
                    break


if __name__ == "__main__":
    main()

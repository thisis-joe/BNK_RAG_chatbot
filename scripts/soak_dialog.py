"""Sample process RSS and host swap on macOS while exercising a single local stack."""
import argparse
import json
import re
import subprocess
from threading import Event, Thread
import time
import uuid

from dev_dialog import ask


def sample(pids):
    rows = subprocess.check_output(["ps", "-o", "pid=,rss=", "-p", ",".join(pids)], text=True)
    usage = {pid: int(rss) for pid, rss in (line.split() for line in rows.splitlines())}
    swap = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True)
    return dict(rss_kib={pid: usage[pid] for pid in pids},
                used_swap_mib=float(re.search(r"used\s*=\s*([0-9.]+)M", swap)[1]))


def exercise(url, stop):
    n = 0
    while not stop.is_set():
        bank = ("BNK경남은행", "BNK부산은행")[n % 2]
        q = ("정기예금 가입기간은?", "정기적금 가입대상은?", "매월 20만원 6개월 적금 추천해줘",
             "정기예금 가입금액은?", "정기예금 가입기간과 가입대상은?")[n % 5]
        try:
            result = ask(url, str(uuid.uuid4()), bank, q, [])
            print(json.dumps(dict(request=n, ms=result["ms"], status=result["status"])), flush=True)
        except Exception as exc:
            print(json.dumps(dict(request=n, error=type(exc).__name__)), flush=True)
        n += 1
        stop.wait(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pids", nargs=3, help="Python Spring MySQL")
    parser.add_argument("--url", default="http://127.0.0.1:18283/api/ask")
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--monitor-only", action="store_true")
    args = parser.parse_args()
    stop = Event()
    if not args.monitor_only:
        Thread(target=exercise, args=(args.url, stop), daemon=True).start()
    start = time.monotonic()
    try:
        while True:
            elapsed = time.monotonic() - start
            print(json.dumps(dict(elapsed=round(elapsed, 2), **sample(args.pids))), flush=True)
            if elapsed >= args.seconds:
                break
            time.sleep(min(5, args.seconds - elapsed))
    finally:
        stop.set()


if __name__ == "__main__":
    main()

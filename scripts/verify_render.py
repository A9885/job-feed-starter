"""Poll <url>/version until its `commit` matches the expected sha (prefix match either way).
Usage: python scripts/verify_render.py --url URL --commit SHA [--timeout-min 12] [--interval 20]"""
import argparse, json, sys, time
from urllib.request import urlopen


def wait(url, commit, timeout_s=720, interval=20, req_timeout=30, opener=urlopen, sleep=time.sleep):
    end = time.monotonic() + timeout_s
    seen = "nothing"
    while True:
        try:
            with opener(url.rstrip("/") + "/version", timeout=req_timeout) as r:
                got = str(json.load(r).get("commit", ""))
            seen = got
            if got and got != "unknown" and (got.startswith(commit) or commit.startswith(got)):
                print(f"OK: {url} serves commit {got}")
                return True
            print(f"waiting: serving {got!r}, want {commit!r}")
        except Exception as ex:  # cold start / deploy restart: 502, timeouts, refused
            seen = f"error {ex!r}"
            print(f"waiting: {seen}")
        if time.monotonic() + interval > end:
            print(f"TIMEOUT: wanted commit {commit}, last saw {seen}", file=sys.stderr)
            return False
        sleep(interval)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--timeout-min", type=float, default=12)
    ap.add_argument("--interval", type=float, default=20)
    a = ap.parse_args(argv)
    return 0 if wait(a.url, a.commit, a.timeout_min * 60, a.interval) else 1


if __name__ == "__main__":
    sys.exit(main())

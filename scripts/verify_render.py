"""Poll <url>/version until its `commit` matches the expected sha (prefix match either way).
Usage: python scripts/verify_render.py --url URL --commit SHA [--timeout-min 12] [--interval 20]
       python scripts/verify_render.py --url URL --commit SHA --once [--commit-age-min M --grace-min 20]

POST-deploy verification only. It must never be a required check that Render's "After CI Checks Pass" waits for
(that would be circular: Render waits for the check, the check waits for Render). --once makes one fast request and,
while the commit is younger than --grace-min, treats "not deployed yet" as pending (exit 0 + warning), not failure."""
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


def once(url, commit, commit_age_min=None, grace_min=20, req_timeout=75, opener=urlopen):
    """-> 0 ok / pending-within-grace, 1 genuine mismatch or unreachable after grace."""
    try:
        with opener(url.rstrip("/") + "/version", timeout=req_timeout) as r:
            got = str(json.load(r).get("commit", ""))
        err = None
    except Exception as ex:
        got, err = "", f"error {ex!r}"
    if got and got != "unknown" and (got.startswith(commit) or commit.startswith(got)):
        print(f"OK: {url} serves commit {got}")
        return 0
    if commit_age_min is not None and commit_age_min < grace_min:
        print(f"::warning::PENDING: {err or 'serving ' + repr(got)}; commit is only {commit_age_min:.0f} min old (grace {grace_min} min)")
        return 0
    print(f"MISMATCH: wanted commit {commit}, saw {err or got!r}", file=sys.stderr)
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--timeout-min", type=float, default=12)
    ap.add_argument("--interval", type=float, default=20)
    ap.add_argument("--once", action="store_true", help="single request, no polling (for scheduled post-deploy checks)")
    ap.add_argument("--commit-age-min", type=float)
    ap.add_argument("--grace-min", type=float, default=20)
    a = ap.parse_args(argv)
    if a.once:
        return once(a.url, a.commit, a.commit_age_min, a.grace_min)
    return 0 if wait(a.url, a.commit, a.timeout_min * 60, a.interval) else 1


if __name__ == "__main__":
    sys.exit(main())

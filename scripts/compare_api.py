"""Diff the same /jobs queries between a local and a remote server.
Usage: compare_api.py (--local-url U | --spawn-local) (--remote-url U | --local-only)"""
import argparse, hashlib, json, os, socket, subprocess, sys, time
from urllib.request import urlopen

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
QUERIES = ["/jobs", "/jobs?city=Pune&q=analyst", "/jobs?city=bangalore", "/jobs?fresher_only=false",
           "/jobs?city=Atlantis", "/jobs?city=Pune&q=ANALYST&fresher_only=true"]


def fetch(base, path, tries=1, wait=20):
    for i in range(tries):
        try:
            with urlopen(base.rstrip("/") + path, timeout=30) as r:
                return r.read()
        except Exception as ex:
            if i == tries - 1:
                raise
            print(f"retry {path} on {base}: {ex!r}")
            time.sleep(wait)


def spawn():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "jobfeed.server"], cwd=ROOT,
                         env={**os.environ, "PORT": str(port)})
    base = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            fetch(base, "/jobs")
            return p, base
        except Exception:
            time.sleep(0.1)
    p.terminate()
    raise SystemExit("local server did not start")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-url")
    ap.add_argument("--spawn-local", action="store_true")
    ap.add_argument("--remote-url")
    ap.add_argument("--local-only", action="store_true")
    ap.add_argument("--retries", type=int, default=6, help="remote attempts (cold start)")
    a = ap.parse_args(argv)
    if not a.local_url and not a.spawn_local:
        ap.error("need --local-url or --spawn-local")
    if not a.local_only and not a.remote_url:
        ap.error("need --remote-url or --local-only")
    proc = None
    try:
        if a.spawn_local:
            proc, a.local_url = spawn()
        bad = 0
        for q in QUERIES:
            l = fetch(a.local_url, q)
            lj = json.loads(l)
            n = len(lj) if isinstance(lj, list) else "?"
            if a.local_only:
                print(f"{q}  count={n}  sha256={hashlib.sha256(l).hexdigest()[:16]}")
                continue
            try:
                rj = json.loads(fetch(a.remote_url, q, a.retries))
            except Exception as ex:
                print(f"FAIL {q}: remote unreachable: {ex!r}", file=sys.stderr)
                return 1
            same = lj == rj
            bad += not same
            print(f"{'MATCH   ' if same else 'MISMATCH'} {q}  local={n} remote={len(rj) if isinstance(rj, list) else '?'}")
        return 1 if bad else 0
    finally:
        if proc:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    sys.exit(main())

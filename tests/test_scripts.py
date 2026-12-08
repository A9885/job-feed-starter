import copy, glob, json, os, sys, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import compare_api, validate_snapshot as vs, verify_render  # noqa: E402

NOW = datetime.now(timezone.utc)
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")


def job(n=1, **kw):
    j = {"id": f"lever:x:{n}", "company": "X", "title": "Intern", "city": "Pune", "cities": ["Pune"],
         "country": "IN", "location": "Pune", "source": "lever", "experience": "Internship",
         "experience_ambiguous": False, "apply_url": f"https://jobs.lever.co/x/{n}",
         "posted_at": None, "first_seen": iso(NOW), "last_verified": iso(NOW)}
    j.update(kw)
    return j


def snap(jobs=None, **kw):
    jobs = jobs if jobs is not None else [job(1), job(2)]
    d = {"schema": 2, "policy": "strict-2", "generated_at": iso(NOW), "last_verified": iso(NOW),
         "sources": [{"company": "X", "ats": "lever", "id": "x", "status": "ok", "count": len(jobs), "listed": 2, "skipped": 0,
                  "error": None, "last_ok": iso(NOW)}],
         "totals": {"jobs": len(jobs), "fresher": len(jobs), "ambiguous": 0, "sources_ok": 1,
                    "sources_failed": 0, "by_source": {"greenhouse": 0, "lever": len(jobs), "ashby": 0}},
         "stats": {}, "jobs": jobs}
    d.update(kw)
    return d


def test_good_snapshot():
    assert vs.check(snap(), max_age_hours=1, min_sources_ok=1) == []


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: d.update(schema=1), "schema"),
    (lambda d: d["jobs"][0].update(apply_url="https://evil.example/x"), "TRUSTED_HOSTS"),
    (lambda d: d["jobs"][0].update(apply_url="http://jobs.lever.co/x/1"), "not https"),
    (lambda d: d["jobs"][1].update(id=d["jobs"][0]["id"]), "duplicate id"),
    (lambda d: d["jobs"][1].update(apply_url="https://jobs.lever.co/x/1/"), "duplicate canonical"),
    (lambda d: d["jobs"][0].update(cities=["Delhi"]), "cities"),
    (lambda d: d["jobs"][0].update(cities=[]), "cities"),
    (lambda d: d.update(generated_at=iso(NOW - timedelta(hours=3))), "stale"),
    (lambda d: d["totals"].update(jobs=5), "totals.jobs"),
    (lambda d: d["jobs"][0].update(last_verified=iso(NOW + timedelta(days=1))), "future"),
])
def test_bad_snapshot(mutate, needle):
    d = copy.deepcopy(snap())
    mutate(d)
    errs = vs.check(d, max_age_hours=1)
    assert any(needle in e for e in errs), errs


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: d["jobs"][0].update(country="US"), "country"),
    (lambda d: d["jobs"][0].update(country=None), "country"),
    (lambda d: d["jobs"][0].update(experience_ambiguous="false"), "boolean"),
    (lambda d: d["jobs"][0].update(stale="yes"), "stale must be a boolean"),
    (lambda d: d["jobs"][0].update(details_truncated=1), "boolean"),
    (lambda d: d["jobs"][0].update(first_seen="yesterday"), "first_seen"),
    (lambda d: d["jobs"][0].update(last_verified="2026-12-08 10:00:00"), "last_verified"),
    (lambda d: d["jobs"][0].update(posted_at="not a date"), "posted_at"),
    (lambda d: d["jobs"][0].update(posted_at=1790000000000), "posted_at"),
    (lambda d: d["jobs"][0].update(cities=["Pune", "Pune"]), "cities"),
    (lambda d: d["jobs"][0].update(cities=["Pune", 3]), "cities"),
    (lambda d: d["jobs"][0].update(title="  "), "title"),
    (lambda d: d["jobs"][0].update(company=7), "company"),
    (lambda d: d["jobs"][0].update(source="workday"), "source"),
    (lambda d: d["jobs"][0].update(qualification=""), "qualification"),
    (lambda d: d.update(generated_at="2026-12-08"), "generated_at"),
    (lambda d: d["sources"][0].update(status="weird"), "status"),
    (lambda d: d["sources"][0].update(count="2"), "count"),
    # provenance: trusted host but another board / another requisition
    (lambda d: d["jobs"][0].update(apply_url="https://jobs.lever.co/someone-else/1"), "does not belong"),
    (lambda d: d["jobs"][0].update(apply_url="https://jobs.lever.co/x/999"), "does not belong"),
    (lambda d: d["jobs"][0].update(id="ashby:x:1"), "id must be"),
])
def test_strict_schema_and_provenance(mutate, needle):
    d = copy.deepcopy(snap())
    mutate(d)
    errs = vs.check(d)
    assert any(needle in e for e in errs), errs


def test_valid_optional_fields_and_new_statuses_pass():
    d = snap()
    d["jobs"][0].update(stale=True, details_truncated=False, qualification="Qualified CA", posted_at=iso(NOW))
    d["sources"][0].update(status="incomplete", empty_streak=2)
    d["totals"].update(sources_ok=0, sources_failed=1)
    assert vs.check(d) == []


def test_verify_render_once_grace_and_mismatch():
    from io import BytesIO
    op = lambda body: (lambda url, timeout: BytesIO(json.dumps(body).encode()))
    assert verify_render.once("http://r", "abc123", opener=op({"commit": "abc123def"})) == 0
    assert verify_render.once("http://r", "abc123", commit_age_min=5, opener=op({"commit": "old"})) == 0   # pending
    assert verify_render.once("http://r", "abc123", commit_age_min=60, opener=op({"commit": "old"})) == 1  # real drift
    assert verify_render.once("http://r", "abc123", commit_age_min=60, opener=op({"commit": "unknown"})) == 1


def test_min_sources_ok():
    assert any("sources ok" in e for e in vs.check(snap(), min_sources_ok=10))


def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}"


def json_handler(fn):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            b = json.dumps(fn(self.path)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    return H


def test_verify_render_success_after_two_polls():
    calls = []
    def fn(path):
        calls.append(path)
        return {"status": "ok", "commit": "old" if len(calls) < 3 else "abc1234567"}
    s, url = serve(json_handler(fn))
    try:
        assert verify_render.wait(url, "abc1234567890def", timeout_s=10, interval=0.05)
        assert len(calls) == 3
    finally:
        s.shutdown()


def test_verify_render_timeout():
    s, url = serve(json_handler(lambda p: {"commit": "old"}))
    try:
        assert not verify_render.wait(url, "abc123", timeout_s=0.2, interval=0.05)
    finally:
        s.shutdown()


def test_compare_api(capsys):
    same = lambda p: [{"q": p}]
    a, ua = serve(json_handler(same))
    b, ub = serve(json_handler(same))
    c, uc = serve(json_handler(lambda p: [] if "Atlantis" in p else [{"q": p}, {"x": 1}]))
    try:
        assert compare_api.main(["--local-url", ua, "--remote-url", ub, "--retries", "1"]) == 0
        assert compare_api.main(["--local-url", ua, "--remote-url", uc, "--retries", "1"]) == 1
        assert "MISMATCH" in capsys.readouterr().out
        assert compare_api.main(["--local-url", ua, "--local-only"]) == 0
        assert compare_api.main(["--local-url", ua, "--remote-url", "http://127.0.0.1:1", "--retries", "1"]) == 1
    finally:
        for s in (a, b, c):
            s.shutdown()


def read(p):
    return open(os.path.join(ROOT, p)).read()


def test_workflows_cheap_checks():
    files = glob.glob(os.path.join(ROOT, ".github/workflows/*.yml"))
    assert files
    for f in files:
        t = open(f).read()
        assert "permissions:" in t, f
        try:
            import yaml
            yaml.safe_load(t)
        except ImportError:
            pass
    pub = read(".github/workflows/publish.yml")
    assert "concurrency:" in pub and "group: pages" in pub and "cancel-in-progress: false" in pub
    assert "pull_request" not in pub.replace("NO pull_request", "")
    assert "pull_request" in read(".github/workflows/ci.yml")
    assert not os.path.exists(os.path.join(ROOT, ".github/workflows/refresh-live-jobs.yml"))


def test_optional_summary_details_validated():
    assert vs.check(snap([job(1, summary="ok", details="ok\n\nmore"), job(2)])) == []
    for kw, needle in [({"summary": "x" * 300}, "summary longer"), ({"details": "y" * 2000}, "details longer"),
                       ({"summary": 5}, "must be a string"), ({"details": "<p>hi</p>"}, "HTML")]:
        assert any(needle in m for m in vs.check(snap([job(1, **kw)]))), kw

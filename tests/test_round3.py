"""Round 3 regressions (one group per audit finding). Deterministic: fake fetchers, fake clocks, synthetic data."""
import hashlib, json, shutil, subprocess, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from jobfeed.feed import min_years
from livefeed import fetch
from livefeed.classify import classify
from livefeed.parse import PARSERS, conflicts, india_cities, is_india
from livefeed.run import build, main

ROOT = Path(__file__).parent.parent
T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
T2 = T1 + timedelta(minutes=30)
PREV = {"jobs": [], "sources": [], "last_verified": None}
CO = [{"name": "Beta", "ats": "ashby", "id": "beta"}, {"name": "Acme", "ats": "lever", "id": "acme"}]


def ash(i, title="Data Intern", **kw):
    d = {"id": i, "title": title, "location": "Pune", "isListed": True, "descriptionPlain": "",
         "jobUrl": f"https://jobs.ashbyhq.com/beta/{i}", "applyUrl": f"https://jobs.ashbyhq.com/beta/{i}",
         "publishedAt": "2026-12-01T00:00:00Z"}
    d.update(kw)
    return d


def lv(i, title="Data Intern", desc=""):
    return {"id": i, "text": title, "country": "IN", "categories": {"location": "Pune"}, "createdAt": 1790000000000,
            "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": desc}


def feed(beta, acme=None):
    """beta/acme: list payload, or an Exception instance to raise."""
    def f(ats, i):
        v = beta if ats == "ashby" else (acme if acme is not None else [])
        if isinstance(v, Exception):
            raise v
        return {"jobs": v} if ats == "ashby" else v
    return f


def src(out, i):
    return next(s for s in out["sources"] if s["id"] == i)


def ids(out):
    return {j["id"] for j in out["jobs"]}


# ================= 1. vacancy lifecycle
def test_explicitly_closed_vacancy_is_never_restored_even_with_a_malformed_row():
    first = build(CO, PREV, T1, feed([ash("a1"), ash("a2")]))
    assert {"ashby:beta:a1", "ashby:beta:a2"} <= ids(first)
    # a1 now unlisted (closed) AND another row is malformed -> board incomplete, but a1 must NOT come back
    second = build(CO, first, T2, feed([ash("a1", isListed=False), ash("a2"), {"id": "zz"}]))
    assert src(second, "beta")["status"] == "incomplete"
    assert "ashby:beta:a1" not in ids(second) and "ashby:beta:a2" in ids(second)


def test_closed_text_vacancy_not_restored_by_incomplete_response():
    first = build(CO, PREV, T1, feed([], [lv("a1"), lv("a2")]))
    second = build(CO, first, T2, feed([], [lv("a1", desc="This position has been filled."), lv("a2"), {"id": "bad"}]))
    assert src(second, "acme")["status"] == "incomplete"
    assert "lever:acme:a1" not in ids(second) and "lever:acme:a2" in ids(second)


def test_closed_vacancy_not_restored_when_the_next_fetch_fails():
    first = build(CO, PREV, T1, feed([ash("a1")]))
    second = build(CO, first, T2, feed([ash("a1", isListed=False)]))        # confirmed closed -> dropped
    third = build(CO, second, T2, feed(RuntimeError("down"), [lv("x")]))      # later outage cannot resurrect it
    assert "ashby:beta:a1" not in ids(second) and "ashby:beta:a1" not in ids(third)


def test_missing_vacancy_is_preserved_while_the_response_is_incomplete():
    first = build(CO, PREV, T1, feed([ash("a1"), ash("a2")]))
    second = build(CO, first, T2, feed([ash("a2"), {"id": "zz"}]))           # a1 absent, one row malformed
    assert "ashby:beta:a1" in ids(second)
    assert next(j for j in second["jobs"] if j["id"] == "ashby:beta:a1")["stale"] is True


def test_three_consecutive_successful_empty_responses_confirm_an_empty_board():
    out = build(CO, PREV, T1, feed([ash("a1")]))
    for k in (1, 2):
        out = build(CO, out, T2, feed([]))
        assert src(out, "beta")["empty_streak"] == k and "ashby:beta:a1" in ids(out)
    out = build(CO, out, T2, feed([]))
    assert "ashby:beta:a1" not in ids(out)


@pytest.mark.parametrize("interrupt", [RuntimeError("down"), [ash("a1"), {"id": "zz"}]], ids=["failed", "malformed-incomplete"])
def test_empty_streak_resets_after_failed_or_incomplete_response(interrupt):
    out = build(CO, PREV, T1, feed([ash("a1")]))
    out = build(CO, out, T2, feed([]))
    out = build(CO, out, T2, feed([]))
    assert src(out, "beta")["empty_streak"] == 2
    out = build(CO, out, T2, feed(interrupt))          # chain broken
    assert src(out, "beta")["empty_streak"] == 0
    out = build(CO, out, T2, feed([]))
    out = build(CO, out, T2, feed([]))
    assert "ashby:beta:a1" in ids(out)                  # only 2 consecutive again: still not confirmed
    out = build(CO, out, T2, feed([]))
    assert "ashby:beta:a1" not in ids(out)


def test_all_boards_down_persists_attempt_metadata_without_claiming_freshness():
    first = build(CO, PREV, T1, feed([ash("a1")], [lv("l1")]))
    down = build(CO, first, T2, feed(RuntimeError("x"), RuntimeError("y")))
    assert down is not None and down["totals"]["sources_ok"] == 0
    assert down["generated_at"] == first["generated_at"] and down["last_verified"] == first["last_verified"]   # NOT fresh
    assert down["last_attempt"] == T2.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert ids(down) == ids(first) and all(j["stale"] for j in down["jobs"])
    assert {s["status"] for s in down["sources"]} == {"failed"} and all(s["error"] for s in down["sources"])


def test_all_boards_down_never_overwrites_valid_data_with_an_empty_or_unknown_snapshot(tmp_path):
    assert build(CO, PREV, T1, feed(RuntimeError("x"), RuntimeError("y"))) is None   # nothing valid to preserve
    first = build(CO, PREV, T1, feed([ash("a1")]))
    late = T1 + timedelta(days=30)                                                    # everything aged out: would be empty
    assert build(CO, first, late, feed(RuntimeError("x"), RuntimeError("y"))) is None
    out, comp = tmp_path / "live.json", tmp_path / "c.json"
    comp.write_text(json.dumps(CO))
    out.write_text('{"keep": "me"}')
    assert main(["--out", str(out), "--companies", str(comp)], now=T1, fetch=feed(RuntimeError("x"), RuntimeError("y"))) == 1
    assert out.read_text() == '{"keep": "me"}'


def test_main_exit_2_when_all_down_but_previous_data_is_kept(tmp_path):
    out, comp = tmp_path / "live.json", tmp_path / "c.json"
    comp.write_text(json.dumps(CO))
    assert main(["--out", str(out), "--companies", str(comp)], now=T1, fetch=feed([ash("a1")])) == 0
    assert main(["--out", str(out), "--companies", str(comp)], now=T2, fetch=feed(RuntimeError("x"), RuntimeError("y"))) == 2
    d = json.loads(out.read_text())
    assert d["generated_at"] == "2026-12-08T10:00:00Z" and d["last_attempt"] == "2026-12-08T10:30:00Z" and len(d["jobs"]) == 1


def test_seven_day_stale_expiry_is_enforced_by_refresh_validator_and_frontend():
    first = build(CO, PREV, T1, feed([ash("a1")]))
    just_under = build(CO, first, T1 + timedelta(days=6, hours=23), feed(RuntimeError("x"), []))
    over = build(CO, first, T1 + timedelta(days=7, minutes=1), feed(RuntimeError("x"), []))
    assert "ashby:beta:a1" in ids(just_under) and "ashby:beta:a1" not in ids(over)
    assert over["stats"]["expired_unverified"] == 1


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_apply_is_withheld_for_ineligible_vacancies():
    html = (ROOT / "docs/index.html").read_text()
    block = re.search(r"// VALIDATION-BEGIN.*?// VALIDATION-END", html, re.S).group(0)
    job = {"id": "lever:acme:u1", "source": "lever", "apply_url": "https://jobs.lever.co/acme/u1", "last_verified": "2026-12-08T10:00:00Z"}
    js = block + f"""
const j = {json.dumps(job)}, t = Date.parse('2026-12-08T12:00:00Z');
console.log(JSON.stringify([applyHref(j, t), applyHref(j, t + 7 * 86400e3 - 2 * 3600e3), applyHref(j, t + 8 * 86400e3),
  applyHref({{...j, apply_url: 'https://jobs.lever.co/other/u1'}}, t)]));"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out == ["https://jobs.lever.co/acme/u1", "https://jobs.lever.co/acme/u1", None, None]


# ================= 2. official application URL verification
def test_elastic_vacancy_pointing_to_airbnb_is_rejected_even_if_requisition_matches():
    co = [{"name": "Elastic", "ats": "greenhouse", "id": "elastic"}]
    job = lambda url: {"id": 77, "title": "Data Intern", "absolute_url": url, "location": {"name": "Pune"}, "offices": [],
                       "content": "", "first_published": "2026-12-01T00:00:00Z"}
    good = build(co, PREV, T1, lambda a, i: {"jobs": [job("https://jobs.elastic.co/jobs?gh_jid=77")]})
    bad = build(co, PREV, T1, lambda a, i: {"jobs": [job("https://careers.airbnb.com/x?gh_jid=77")]})
    assert len(good["jobs"]) == 1 and good["stats"]["skipped_provenance"] == 0
    assert bad["jobs"] == [] and bad["stats"]["skipped_provenance"] == 1


# ================= 3. fresher eligibility
@pytest.mark.parametrize("title,desc,kind", [
    ("Data Intern", "3 years required.", "years"),
    ("Data Intern", "3 years of experience is not required.", "fresher"),
    ("Analyst", "Freshers welcome; 18 months of experience required", "ambiguous"),
    ("Data Intern", "Minimum 18 months of experience required.", "ambiguous"),
    ("Data Intern", "Minimum 2 years required.", "years"),
    ("Analyst", "Freshers welcome. 3+ years of experience is preferred.", "fresher"),
    ("Analyst", "Freshers welcome. 3+ years preferred. 18 months of experience required.", "ambiguous"),
    ("Analyst", "Candidates need 1.5 years of experience.", "ambiguous"),
    ("Analyst", "Freshers welcome. 1.5 years of experience is nice to have.", "fresher"),
    ("Analyst", "Freshers welcome. 4 years of experience required.", "years"),
    ("Analyst", "We are not looking for freshers. 0-1 years", "negated"),
    ("Internal Tools Engineer", "Internal transfer candidates welcome.", "nosignal"),
    ("Operations Associate", "Open to internal transfer. Experience of 6 months.", "fresher"),
    ("Field Facilitator", "A 6 months contractual role for candidates from the community.", "nosignal"),
    ("Field Facilitator", "Candidates should have experience; contract duration is 6 months.", "nosignal"),
])
def test_contextual_experience(title, desc, kind):
    assert classify(title, desc)[0] == kind


def test_mandatory_requirement_overrides_fresher_signals_and_ambiguity_is_flagged_not_confirmed():
    out = build([{"name": "Acme", "ats": "lever", "id": "acme"}], PREV, T1,
                lambda a, i: [lv("a1", "Analyst", "Freshers welcome; 18 months of experience required"),
                              lv("a2", "Data Intern", "3 years required"), lv("a3", "Data Intern", "")])
    by = {j["id"]: j for j in out["jobs"]}
    assert set(by) == {"lever:acme:a1", "lever:acme:a3"}
    assert by["lever:acme:a1"]["experience_ambiguous"] is True and by["lever:acme:a3"]["experience_ambiguous"] is False


@pytest.mark.parametrize("text,want", [("1.5 years", 1), ("Internal transfer", None), ("refresher course", None),
                                       ("Internship", 0), ("Fresher", 0), ("18 months", 1)])
def test_min_years_word_boundaries_and_decimals(text, want):
    assert min_years(text) == want


def test_qualified_ca_fresher_still_works():
    kind, label = classify("Assistant Manager - Finance", "Qualified CA - Fresher. Newly qualified Chartered Accountant.")
    assert kind == "fresher" and "description" in label


# ================= 4. location validation
@pytest.mark.parametrize("text", ["Delhi, NY, India", "Delhi, NY", "Hyderabad, Pakistan, India", "Pune, Texas, India", "Mumbai, UK"])
def test_contradictory_or_non_indian_locations_are_not_india(text):
    assert is_india(text) is False


def test_contradiction_is_quarantined_not_resolved_by_precedence():
    assert conflicts([("Delhi, NY, India", None)]) and conflicts([("Delhi, NY, India", True)])
    res = PARSERS["lever"]([{"id": "a", "text": "Intern", "country": "IN", "categories": {"location": "Delhi, NY, India"},
                             "hostedUrl": "https://jobs.lever.co/b/a", "descriptionPlain": ""}])[0]
    assert len(res) == 0 and res.conflicts == 1
    out = build([{"name": "B", "ats": "lever", "id": "b"}], PREV, T1,
                lambda a, i: [{"id": "a", "text": "Data Intern", "country": "IN", "categories": {"location": "Delhi, NY, India"},
                               "hostedUrl": "https://jobs.lever.co/b/a", "descriptionPlain": ""}])
    assert out["jobs"] == [] and out["stats"]["excluded_location_conflict"] == 1


@pytest.mark.parametrize("pairs,cities", [
    ([("Delhi, India", None)], ["New Delhi"]), ([("Surat", True)], ["Surat"]),
    ([("Bengaluru; Pune / Mumbai", None)], ["Bengaluru", "Pune", "Mumbai"]),
    ([("Pune, India", None), ("London, UK", None)], ["Pune"])])
def test_valid_cities_and_multi_city_vacancies_preserved(pairs, cities):
    assert not conflicts(pairs) and india_cities(pairs)[0] == cities


# ================= 6. refresh execution budget
class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class SlowOpener:
    """Each open() costs `cost` seconds on the fake clock and then fails with HTTP 503 (optionally Retry-After)."""
    def __init__(self, clock, cost, ra=None):
        self.clock, self.cost, self.ra, self.calls, self.timeouts = clock, cost, ra, 0, []

    def open(self, req, timeout=0):
        import io, urllib.error
        from email.message import Message
        self.calls += 1
        self.timeouts.append(timeout)
        self.clock.t += self.cost
        h = Message()
        if self.ra is not None:
            h["Retry-After"] = str(self.ra)
        raise urllib.error.HTTPError("u", 503, "x", h, io.BytesIO(b""))


def test_no_attempt_starts_after_the_deadline_and_socket_timeout_is_capped_by_time_left(monkeypatch):
    clk = Clock()
    op = SlowOpener(clk, cost=8)
    monkeypatch.setattr(fetch, "_opener", op)
    sleeps = []
    with pytest.raises(RuntimeError):
        fetch.fetch_json("lever", "acme", timeout=20, sleep=lambda s: setattr(clk, "t", clk.t + s) or sleeps.append(s),
                         deadline=10, clock=clk)
    assert op.timeouts[0] == 10 and all(t <= 20 for t in op.timeouts)
    assert op.calls < 3 and clk.t <= 10 + 8          # in-flight attempt may overrun by one operation, nothing starts after


def test_retry_wait_that_would_cross_the_deadline_is_refused(monkeypatch):
    clk = Clock()
    op = SlowOpener(clk, cost=0, ra=25)
    monkeypatch.setattr(fetch, "_opener", op)
    with pytest.raises(RuntimeError, match="exceed the run time budget"):
        fetch.fetch_json("lever", "acme", sleep=lambda s: None, deadline=20, clock=clk)
    assert op.calls == 1


def test_deadline_checked_between_body_chunks(monkeypatch):
    import io
    clk = Clock()

    class Slow(io.BytesIO):
        def read(self, n=-1):
            clk.t += 6
            return super().read(10)

    class Op:
        def open(self, req, timeout=0):
            return Slow(b'{"jobs": [' + b"1," * 100 + b"2]}")

    monkeypatch.setattr(fetch, "_opener", Op())
    with pytest.raises(RuntimeError, match="while reading"):
        fetch.fetch_json("ashby", "acme", deadline=15, clock=clk)


def test_budget_is_documented_as_soft_with_a_hard_workflow_timeout():
    wf = (ROOT / ".github/workflows/publish.yml").read_text()
    assert "timeout-minutes: 9" in wf and "HARD stop" in wf and "soft" in wf.lower()
    assert fetch.RUN_BUDGET + 20 + 30 < 9 * 60 < 10 * 60       # budget + one socket op + parsing fits the step, and the step fits the job
    doc = (ROOT / "docs/DEPLOY.md").read_text()
    assert "soft deadline" in doc and "not a hard" in doc


# ================= 7. original assignment files untouched
def test_original_assignment_tests_are_byte_identical():
    h = lambda f: hashlib.sha256((ROOT / "tests" / f).read_bytes()).hexdigest()
    assert h("test_feed.py") == "7c8ca61aed21ab985d9c713ee2e5be4bec4e9860ffe465f24c6b57c775402fb5"
    assert h("test_search.py") == "1fd7c05b1031401a0721e9b08dde3c6d72dd67b1d31d7cb7cec224e0e7ace16f"

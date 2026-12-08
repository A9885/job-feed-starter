"""Release-blocker patch: the five residual defects from the acceptance audit of 8528bb0. Deterministic, synthetic data."""
import io, re, urllib.error
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
import pytest
from livefeed import fetch
from livefeed.classify import classify
from livefeed.parse import PARSERS
from livefeed.run import build

ROOT = Path(__file__).parent.parent
T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
T2 = T1 + timedelta(minutes=30)
PREV = {"jobs": [], "sources": [], "last_verified": None}
CO = [{"name": "Beta", "ats": "ashby", "id": "beta"}]


def ash(i, title="Data Intern", **kw):
    d = {"id": i, "title": title, "location": "Pune", "isListed": True, "descriptionPlain": "",
         "jobUrl": f"https://jobs.ashbyhq.com/beta/{i}", "applyUrl": f"https://jobs.ashbyhq.com/beta/{i}",
         "publishedAt": "2026-12-01T00:00:00Z"}
    d.update(kw)
    return d


def run(items, prev=PREV, now=T1):
    if isinstance(items, Exception):
        def f(a, i):
            raise items
    else:
        f = lambda a, i: {"jobs": items}
    return build(CO, prev, now, f)


ids = lambda out: {j["id"] for j in out["jobs"]}


# ================= 1. closure evidence is never lost
def test_closed_A_then_null_null_keeps_the_closure():
    first = run([ash("A"), ash("B")])
    second = run([ash("A", isListed=False), None, None], first, T2)       # was: parse aborted, A came back
    assert "ashby:beta:A" not in ids(second)
    assert "ashby:beta:B" in ids(second) and second["jobs"][0]["stale"] is True   # unconfirmed missing stays (stale)
    assert next(s for s in second["sources"])["status"] == "incomplete"


def test_closed_A_alongside_malformed_nested_fields_keeps_the_closure():
    first = run([ash("A"), ash("B"), ash("C")])
    bad_nested = [ash("X", secondaryLocations=5), ash("Y", address="oops", secondaryLocations=[{"location": 7}]),
                  ash("Z", descriptionPlain={"not": "text"})]
    second = run([ash("A", isListed=False)] + bad_nested, first, T2)
    assert "ashby:beta:A" not in ids(second) and {"ashby:beta:B", "ashby:beta:C"} <= ids(second)
    res, _ = PARSERS["ashby"]({"jobs": [ash("A", isListed=False)] + bad_nested})
    assert res.closed_ids == {"A"} and res.bad >= 2


def test_closed_record_overrides_an_open_duplicate_with_the_same_requisition_id():
    first = run([ash("A")])
    for order in ([ash("A", isListed=False), ash("A")], [ash("A"), ash("A", isListed=False)]):
        out = run(order, first, T2)
        assert "ashby:beta:A" not in ids(out)
        assert "ashby:beta:A" not in ids(run(order))            # also on a first-ever run


def test_closed_text_overrides_open_duplicate_and_failed_refresh_does_not_restore():
    lever = lambda items: build([{"name": "Acme", "ats": "lever", "id": "acme"}], first_prev[0], T2, lambda a, i: items)
    mk = lambda i, d="": {"id": i, "text": "Data Intern", "country": "IN", "categories": {"location": "Pune"},
                          "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": d}
    first_prev = [PREV]
    first = lever([mk("A")])
    first_prev[0] = first
    both = lever([mk("A", "This position has been filled."), mk("A")])
    assert both["jobs"] == []
    first_prev[0] = both
    failed = build([{"name": "Acme", "ats": "lever", "id": "acme"}], both, T2, lambda a, i: (_ for _ in ()).throw(RuntimeError("down")))
    assert failed is None or "lever:acme:A" not in ids(failed)       # nothing valid left to preserve; never resurrected


def test_failed_refresh_after_confirmed_closure_does_not_restore():
    first = run([ash("A"), ash("B")])
    closed = run([ash("A", isListed=False), ash("B")], first, T2)
    assert ids(closed) == {"ashby:beta:B"}
    down = run(RuntimeError("down"), closed, T2 + timedelta(minutes=30))
    assert ids(down) == {"ashby:beta:B"}


def test_a_response_with_no_usable_record_is_still_a_failed_fetch():
    for bad in ([None, None], [1, 2, 3], [{"id": 1}]):
        with pytest.raises(ValueError):
            PARSERS["ashby"]({"jobs": bad})
    first = run([ash("A")])
    out = run([None, None, None], first, T2)
    assert next(s for s in out["sources"])["status"] == "failed" and "ashby:beta:A" in ids(out)


# ================= 3. clause-level experience evidence
@pytest.mark.parametrize("title,desc,kind", [
    ("Data Intern", "3 years not required, but 2 years of experience required.", "years"),
    ("Data Intern", "3+ years of experience.", "ambiguous"),
    ("Data Intern", "3+ years of experience is a plus.", "fresher"),
    ("Data Intern", "3 years of experience is not required.", "fresher"),
    ("Data Intern", "No experience required, though 3 years of experience preferred.", "fresher"),
    ("Data Intern", "3+ years preferred, but minimum 2 years required.", "years"),
    ("Data Intern", "Experience is not required, 2 years required for the lead track.", "years"),
    ("Analyst", "Freshers welcome. 3+ years preferred, but 18 months of experience required.", "ambiguous"),
    ("Analyst", "Freshers welcome. 3 years not required, 18 months of experience is a must.", "ambiguous"),
    ("Assistant Manager - Finance", "Qualified CA - Fresher. Newly qualified Chartered Accountant (ICAI).", "fresher"),
    ("Assistant Manager - Finance", "Qualified CA fresher. 5 years of experience not required, but CA is required.", "fresher"),
])
def test_clause_level_experience(title, desc, kind):
    assert classify(title, desc)[0] == kind


# ================= 4. URL parity (the shared fixtures also run against ingestion; see test_schema_parity.py)
def test_blank_duplicate_requisition_parameter_is_ambiguous():
    from livefeed.provenance import apply_url_ok
    ok = "https://jobs.elastic.co/jobs?gh_jid=42"
    assert apply_url_ok("greenhouse", "elastic", "42", ok)
    for q in ("?gh_jid=42&gh_jid=", "?gh_jid=&gh_jid=42", "?gh_jid="):
        assert not apply_url_ok("greenhouse", "elastic", "42", "https://jobs.elastic.co/jobs" + q)
    assert apply_url_ok("greenhouse", "elastic", "42", ok + "&utm_source=")        # unrelated blank params are fine


# ================= 5. remaining request budget
class Op:
    def __init__(self):
        self.timeouts = []

    def open(self, req, timeout=0):
        self.timeouts.append(timeout)
        return io.BytesIO(b'{"jobs": []}')


def test_timeout_is_never_raised_above_the_time_left(monkeypatch):
    op = Op()
    monkeypatch.setattr(fetch, "_opener", op)
    now = [100.0]
    fetch.fetch_json("ashby", "beta", deadline=100.2, clock=lambda: now[0])
    assert op.timeouts == [pytest.approx(0.2)]            # was 1.0 (a one-second floor beyond the budget)
    fetch.fetch_json("ashby", "beta", deadline=130, clock=lambda: now[0])
    assert op.timeouts[-1] == 20                           # normal cap unchanged
    with pytest.raises(RuntimeError, match="budget exhausted"):
        fetch.fetch_json("ashby", "beta", deadline=100.0, clock=lambda: now[0])
    assert len(op.timeouts) == 2                           # nothing started at/after the deadline


def test_soft_deadline_and_hosted_step_timeout_still_documented():
    wf = (ROOT / ".github/workflows/publish.yml").read_text()
    assert "timeout-minutes: 9" in wf and "HARD stop" in wf
    assert "max(1," not in (ROOT / "livefeed/fetch.py").read_text()
    assert fetch.RUN_BUDGET + 20 + 30 < 9 * 60


# ================= 2. page keeps Apply expiry honest without a reload (behaviour verified in a browser; see report)
def test_page_rechecks_apply_on_tick_visibility_and_before_opening():
    html = (ROOT / "docs/index.html").read_text()
    assert "function lockApply" in html and "function recheckApply" in html
    assert re.search(r"function tick\(\) \{[^}]*querySelectorAll\('a\.apply'\)\.forEach\(recheckApply\)", html, re.S)
    assert "document.addEventListener('visibilitychange'" in html
    assert all(ev in html for ev in ("'pointerdown'", "'click'", "'auxclick'")) and "if (!recheckApply(a)) e.preventDefault()" in html
    assert "aria-disabled" in html and "a.tabIndex = 0" in html     # disabled in place: same element keeps focus

"""QA round 2 regressions: classifier, location, provenance, min_years, Retry-After, workflow safety. SYNTHETIC inputs."""
import io, re, urllib.error
from email.message import Message
from pathlib import Path
import pytest
from jobfeed.feed import min_years, is_fresher
from livefeed import fetch
from livefeed.classify import classify, qualification
from livefeed.parse import PARSERS, conflicts, india_cities, is_india
from livefeed.provenance import apply_url_ok

ROOT = Path(__file__).parent.parent


# ---- classifier
@pytest.mark.parametrize("desc", [
    "We are not looking for freshers.", "We do not hire freshers for this role.", "Not hiring entry level candidates.",
    "Freshers please do not apply.", "We don't consider fresh graduates.", "Not currently seeking freshers."])
def test_explicit_negations(desc):
    assert classify("Associate Analyst", desc + " 0-1 years")[0] == "negated"
    assert classify("Data Intern", desc)[0] == "negated"


def test_mandatory_experience_beats_intern_and_entry_level_titles():
    assert classify("Data Intern", "Candidates must have minimum 4 years of experience.")[0] == "years"
    assert classify("Graduate Engineer", "Requires at least 3 years of industry experience.")[0] == "years"
    assert classify("Entry Level Analyst", "5+ years of professional experience required.")[0] == "years"


def test_preferred_experience_does_not_exclude():
    assert classify("Data Intern", "3+ years of experience is a plus.")[0] == "fresher"
    assert classify("Analyst", "Freshers welcome. Ideally 3+ years of experience, nice to have.")[0] == "fresher"
    assert classify("Analyst", "5 years of experience preferred.")[0] == "nosignal"


def test_later_four_year_requirement_beats_earlier_zero_to_two():
    d = "Our analysts usually have 0-2 years in the field. For this role you must have 4+ years of experience."
    assert classify("Analyst", d)[0] == "years"
    assert classify("Analyst", "0-2 years of experience required.")[0] == "fresher"


def test_assistant_manager_qualified_ca_fresher():
    d = "Qualified CA - Fresher. Must be a newly qualified Chartered Accountant (ICAI)."
    kind, label = classify("Assistant Manager - Finance", d)
    assert kind == "fresher" and "description" in label
    q = qualification("Assistant Manager - Finance", d)
    assert "Qualified CA" in q and "ICAI" in q
    assert classify("Assistant Manager - Finance", "Fresher. 4+ years experience required.")[0] == "years"
    assert classify("Manager - Finance", d)[0] == "senior"      # plain Manager stays senior
    assert qualification("Intern", "We are in California (ca).") is None


# ---- min_years
@pytest.mark.parametrize("text,want", [
    ("0-2 yrs", 0), ("1-3 years", 1), ("5+ years", 5), ("6 months", 0), ("6-12 months", 0), ("18 months", 1),
    ("24 months", 2), ("1.5 years", 1), ("2025 batch", 0), ("Class of 2024", 0), ("2024", None), ("10 LPA", None),
    ("Level 3 role", None), ("3", 3), ("1-3", 1), ("Fresher", 0), ("Internship", 0), ("", None)])
def test_min_years_units_and_unrelated_numbers(text, want):
    assert min_years(text) == want


def test_is_fresher_uses_improved_min_years():
    assert is_fresher({"experience": "6 months"}) and not is_fresher({"experience": "2024 graduates only"} | {"experience": "2024"})


# ---- location
@pytest.mark.parametrize("text,want", [
    ("Delhi, NY", False), ("Delhi, New York", False), ("Delhi, Ontario", False), ("Hyderabad, Pakistan", False),
    ("Delhi, India", True), ("New Delhi", True), ("Surat, Gujarat", True), ("Pune, IN", True), ("Nashik", True),
    ("Bengaluru; Pune", True), ("London, UK", False), ("Remote, India", True)])
def test_location_filter(text, want):
    assert is_india(text) is want


def test_multi_city_preserved_and_surat_recognised():
    assert india_cities([("Surat; Pune / Mumbai", None)])[0] == ["Surat", "Pune", "Mumbai"]
    assert india_cities([("Pune, India", None), ("London, UK", None)])[0] == ["Pune"]


def test_conflicting_evidence_is_flagged_not_invented():
    assert conflicts([("London, UK", True)]) and conflicts([("Pune, India", False)]) and not conflicts([("Pune", True)])
    gh = {"jobs": [{"id": 1, "title": "Intern", "absolute_url": "https://boards.greenhouse.io/b/jobs/1",
                    "location": {"name": "Pune"}, "offices": [], "content": ""}]}
    assert len(PARSERS["greenhouse"](gh)[0]) == 1
    lever = [{"id": "a", "text": "Intern", "country": "IN", "categories": {"location": "London, UK"},
              "hostedUrl": "https://jobs.lever.co/b/a", "descriptionPlain": ""}]
    res = PARSERS["lever"](lever)[0]
    assert len(res) == 0 and res.conflicts == 1


def test_ashby_secondary_location_country_metadata():
    base = {"id": "i", "title": "Intern", "jobUrl": "https://jobs.ashbyhq.com/b/i", "applyUrl": "https://jobs.ashbyhq.com/b/i",
            "location": "Singapore", "address": {"postalAddress": {"addressCountry": "Singapore"}},
            "secondaryLocations": [{"location": "Remote", "address": {"postalAddress": {"addressCountry": "India"}}},
                                   {"location": "Delhi", "address": {"postalAddress": {"addressCountry": "United States"}}}]}
    res = PARSERS["ashby"]({"jobs": [base]})[0]
    assert len(res) == 1 and res[0]["cities"] == ["Remote (India)"]


# ---- provenance
@pytest.mark.parametrize("ats,board,nid,url,ok", [
    ("lever", "acme", "u1", "https://jobs.lever.co/acme/u1", True),
    ("lever", "acme", "u1", "https://jobs.lever.co/other/u1", False),
    ("lever", "acme", "u1", "https://jobs.lever.co/acme/u2", False),
    ("ashby", "acme", "u1", "https://jobs.ashbyhq.com/acme/u1", True),
    ("ashby", "acme", "u1", "https://jobs.ashbyhq.com/evil/u1", False),
    ("greenhouse", "acme", "55", "https://job-boards.eu.greenhouse.io/acme/jobs/55", True),
    ("greenhouse", "acme", "55", "https://boards.greenhouse.io/other/jobs/55", False),
    ("greenhouse", "acme", "55", "https://boards.greenhouse.io/acme/jobs/56", False),
    ("greenhouse", "airbnb", "55", "https://careers.airbnb.com/x?gh_jid=55", True),
    ("greenhouse", "elastic", "55", "https://careers.airbnb.com/x?gh_jid=55", False),  # another company's career site
    ("greenhouse", "acme", "55", "https://careers.airbnb.com/x?gh_jid=55", False),     # unbound board
    ("greenhouse", "airbnb", "55", "https://careers.airbnb.com/x?gh_jid=56", False),
    ("greenhouse", "airbnb", "55", "https://careers.airbnb.com/x", False),
    ("greenhouse", "elastic", "55", "https://jobs.elastic.co/jobs?gh_jid=55&gh_jid=55", True),
    ("greenhouse", "airbnb", "55", "https://careers.airbnb.com/x?gh_jid=55&gh_jid=9", False),
    ("lever", "acme", "u1", "https://jobs.lever.co:443/acme/u1", True),          # default https port is fine
    ("lever", "acme", "u1", "https://jobs.lever.co:8443/acme/u1", False),
    ("lever", "acme", "u1", "https://user:pw@jobs.lever.co/acme/u1", False),
    ("lever", "acme", "u1", "http://jobs.lever.co/acme/u1", False),
    ("lever", "acme", "u1", "https://jobs.lever.co/acme/u1/", False),
    ("workday", "acme", "1", "https://jobs.lever.co/acme/1", False)])
def test_apply_url_provenance(ats, board, nid, url, ok):
    assert apply_url_ok(ats, board, nid, url) is ok


# ---- Retry-After
def _http(code, ra=None):
    h = Message()
    if ra is not None:
        h["Retry-After"] = ra
    return urllib.error.HTTPError("u", code, "x", h, io.BytesIO(b""))


class _Opener:
    def __init__(self, *errs):
        self.errs, self.calls = list(errs), 0

    def open(self, req, timeout=0):
        self.calls += 1
        e = self.errs.pop(0)
        if e is None:
            return io.BytesIO(b'{"jobs": []}')
        raise e


def test_retry_after_parsing():
    assert fetch.retry_after("7") == 7 and fetch.retry_after("") is None and fetch.retry_after("soon") is None
    assert fetch.retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0


def test_retry_after_honored_then_succeeds(monkeypatch):
    op = _Opener(_http(429, "5"), None)
    monkeypatch.setattr(fetch, "_opener", op)
    slept = []
    assert fetch.fetch_json("greenhouse", "acme", sleep=slept.append) == {"jobs": []}
    assert slept == [5] and op.calls == 2


def test_retry_after_over_budget_fails_fast(monkeypatch):
    op = _Opener(_http(429, "600"), None)
    monkeypatch.setattr(fetch, "_opener", op)
    slept = []
    with pytest.raises(RuntimeError, match="exceeds budget"):
        fetch.fetch_json("greenhouse", "acme", sleep=slept.append)
    assert slept == [] and op.calls == 1


def test_run_budget_stops_starting_new_boards():
    out = fetch.fetch_all([{"ats": "lever", "id": "a"}], lambda a, i: {}, budget=-1)
    assert out == [(None, "time budget exhausted before this board started")]


# ---- workflow safety (static: no YAML lib needed)
PUB = "\n".join(l for l in (ROOT / ".github/workflows/publish.yml").read_text().splitlines() if not l.lstrip().startswith("#"))


def test_publish_is_fail_closed():
    assert "| tee" not in PUB
    assert re.search(r"defaults:\s+run:\s+shell: bash", PUB)
    runs = re.findall(r"run: \|\n((?:\s{10,}.*\n)+)", PUB)
    assert runs and all(r.lstrip().startswith("set -euo pipefail") for r in runs)
    assert "scripts/validate_snapshot.py \"$F\" $AGE >" in PUB


def test_pages_deploy_is_main_only():
    deploy = PUB[PUB.index("\n  deploy:"):PUB.index("\n  verify:")]
    assert "github.ref == 'refs/heads/main'" in deploy and "Refuse to deploy from anything but main" in deploy


def test_render_verification_is_not_a_blocking_check():
    assert "verify_render" not in PUB and "verify-render" not in PUB       # nothing in the push workflow waits for Render
    v = (ROOT / ".github/workflows/verify-render.yml").read_text()
    on = v[v.index("\non:"):v.index("\npermissions")]
    assert "push" not in on and "pull_request" not in on and "schedule" in on
    assert "--once" in v

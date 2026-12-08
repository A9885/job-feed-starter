"""FresherFeed 2.0: strict fresher-only feed, 50 verified boards, case-insensitive board slug, landing-page structure."""
import json, re, shutil, subprocess, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from livefeed.classify import classify
from livefeed.fetch import build_url, fetch_all
from livefeed.provenance import apply_url_ok
from livefeed.run import build, main

ROOT = Path(__file__).parent.parent
HTML = (ROOT / "docs/index.html").read_text()
T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
PREV = {"jobs": [], "sources": [], "last_verified": None}
CO = [{"name": "Acme", "ats": "lever", "id": "acme"}]


def lever(i, title, desc="", **kw):
    d = {"id": i, "text": title, "country": "IN", "categories": {"location": "Pune"}, "createdAt": 1790000000000,
         "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": desc}
    d.update(kw)
    return d


# ================= 1. strict fresher-only feed
@pytest.mark.parametrize("title,desc", [
    ("Analyst", "Freshers welcome. 1+ years of experience required."),
    ("Analyst", "Entry level. Minimum 1 year of experience."),
    ("Analyst", "Freshers welcome. 1-3 years of experience."),
    ("Analyst", "Entry level role. Experience: 6 months to 1.5 years."),
    ("Account Executive", "Demonstrated experience managing sales cycles (6 months+). Freshers welcome."),
    ("Data Intern", "Requires 1 year of experience."),
    ("Backend Engineer", "Completed B.Tech or BCA."),                      # degree alone says nothing about experience
    ("Associate Analyst", "Join our team."),                                 # junior title only
])
def test_unconfirmed_or_experience_required_is_never_published(title, desc):
    kind = classify(title, desc)[0]
    assert kind != "fresher", (title, desc, kind)


@pytest.mark.parametrize("title,desc", [
    ("Software Engineer Intern", ""),
    ("Graduate Engineer Trainee", ""),
    ("Analyst", "Freshers welcome. 0-2 years of experience."),
    ("Analyst", "No prior experience required."),
    ("Associate Analyst", "Entry level role."),
    ("Tax Associate", "Newly qualified CA preferred. Freshers welcome."),
    ("Research Analyst", "2026 batch graduates may apply."),
])
def test_explicit_fresher_opportunities_are_accepted(title, desc):
    assert classify(title, desc)[0] == "fresher"


def test_ambiguous_records_are_excluded_but_kept_for_diagnostics():
    items = [lever("a", "Data Intern"), lever("b", "Analyst", "Freshers welcome. 1+ years required."),
             lever("c", "Ops Associate"), lever("d", "Analyst", "Entry level. 0-1 years.")]
    diag = []
    out = build(CO, PREV, T1, lambda a, i: items, diag)
    assert {j["id"] for j in out["jobs"]} == {"lever:acme:a", "lever:acme:d"}
    assert all(j["experience_ambiguous"] is False for j in out["jobs"])
    assert out["totals"]["ambiguous"] == 0 and out["stats"]["excluded_ambiguous"] == 2
    assert {d["id"] for d in diag} == {"lever:acme:b", "lever:acme:c"} and all(d["reason"] for d in diag)


def test_previously_published_ambiguous_vacancy_is_not_carried_forward():
    prev = build(CO, PREV, T1, lambda a, i: [lever("a", "Data Intern")])
    old = dict(prev["jobs"][0], experience_ambiguous=True)           # an old snapshot that still published it
    out = build(CO, dict(prev, jobs=[old]), T1 + timedelta(minutes=30), lambda a, i: (_ for _ in ()).throw(RuntimeError("down")))
    assert out is None or all(not j["experience_ambiguous"] for j in out["jobs"])


def test_diagnostics_file_is_written_only_on_request_and_never_public(tmp_path):
    comp = tmp_path / "c.json"; comp.write_text(json.dumps(CO))
    f = lambda a, i: [lever("b", "Analyst", "Freshers welcome. 1+ years required."), lever("a", "Data Intern")]
    out, diag = tmp_path / "live.json", tmp_path / "diag.json"
    assert main(["--out", str(out), "--companies", str(comp), "--diagnostics", str(diag)], now=T1, fetch=f) == 0
    pub = json.loads(out.read_text())
    assert [j["id"] for j in pub["jobs"]] == ["lever:acme:a"] and "diagnostics" not in json.dumps(pub)
    assert json.loads(diag.read_text())["excluded_ambiguous"] == 1
    out2 = tmp_path / "live2.json"
    assert main(["--out", str(out2), "--companies", str(comp)], now=T1, fetch=f) == 0 and not (tmp_path / "diag2.json").exists()


def test_validator_rejects_ambiguous_vacancy():
    from scripts.validate_snapshot import check
    d = json.loads((ROOT / "docs/live_jobs.json").read_text())
    now = datetime.fromisoformat(d["generated_at"].replace("Z", "+00:00"))
    assert check(d, now=now) == []
    d["jobs"][0]["experience_ambiguous"] = True
    d["totals"]["ambiguous"], d["totals"]["fresher"] = 1, d["totals"]["fresher"] - 1
    assert any("never published" in e for e in check(d, now=now))


def test_committed_seed_is_strict_and_valid():
    d = json.loads((ROOT / "docs/live_jobs.json").read_text())
    assert d["totals"]["ambiguous"] == 0 and not any(j["experience_ambiguous"] for j in d["jobs"])
    assert d["totals"]["sources_ok"] + d["totals"]["sources_failed"] == len(d["sources"])


# ================= 2. 50 verified boards
def test_directory_has_unique_valid_boards_and_keeps_the_original_20():
    cos = json.loads((ROOT / "livefeed/companies.json").read_text())
    n = len(cos)
    assert n >= 50 and len({(c["ats"], c["id"]) for c in cos}) == n and len({c["name"] for c in cos}) == n  # count is configuration, identities must be unique
    for c in cos:
        build_url(c["ats"], c["id"])                                      # allow-listed ATS + valid id, raises otherwise
    original = ["databricks", "okta", "gitlab", "elastic", "twilio", "newrelic", "sumologic", "groww", "inmobi", "airbnb",
                "coinbase", "datadog", "paytm", "meesho", "cred", "mindtickle", "zeta", "sarvam", "openai", "notion"]
    assert [c["id"] for c in cos[:20]] == original
    assert {"greenhouse", "lever", "ashby"} <= {c["ats"] for c in cos} <= {"greenhouse", "lever", "ashby", "smartrecruiters"}


def test_seed_reports_real_configured_and_connected_counts():
    d = json.loads((ROOT / "docs/live_jobs.json").read_text())
    cos = json.loads((ROOT / "livefeed/companies.json").read_text())
    assert [(s["ats"], s["id"]) for s in d["sources"]] == [(c["ats"], c["id"]) for c in cos]
    assert len(d["sources"]) == len(cos) and d["totals"]["sources_ok"] + d["totals"]["sources_failed"] == len(cos)


def test_fifty_boards_fetch_concurrently_and_one_outage_does_not_stop_the_rest():
    cos = [{"name": f"C{i}", "ats": "lever", "id": f"c{i}"} for i in range(50)]

    def f(ats, bid):
        time.sleep(0.05)
        if bid == "c7":
            raise RuntimeError("HTTP 503")
        return []
    t = time.monotonic()
    res = fetch_all(cos, f)
    assert time.monotonic() - t < 50 * 0.05 * 0.6          # clearly faster than sequential
    assert [bool(e) for _, e in res].count(True) == 1 and len(res) == 50


# ================= 3. Apply URL: the board slug may differ in case (Ashby serves /Tekion/ for board "tekion")
def test_ashby_board_slug_is_case_insensitive_but_requisition_and_board_still_bound():
    u = "https://jobs.ashbyhq.com/Tekion/e7d565d0-ef7a-4f2a-91b6-d03ed7ea9c60"
    assert apply_url_ok("ashby", "tekion", "e7d565d0-ef7a-4f2a-91b6-d03ed7ea9c60", u)
    assert not apply_url_ok("ashby", "tekion", "E7D565D0-ef7a-4f2a-91b6-d03ed7ea9c60", u)       # requisition is exact
    assert not apply_url_ok("ashby", "other", "e7d565d0-ef7a-4f2a-91b6-d03ed7ea9c60", u)
    assert not apply_url_ok("ashby", "tekion", "e7d565d0-ef7a-4f2a-91b6-d03ed7ea9c60", u + "/application")
    assert apply_url_ok("greenhouse", "figma", "123", "https://job-boards.greenhouse.io/Figma/jobs/123")
    assert not apply_url_ok("greenhouse", "figma", "123", "https://job-boards.greenhouse.io/figma2/jobs/123")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_frontend_applyok_matches_python_for_case_and_binding():
    block = re.search(r"// VALIDATION-BEGIN.*?// VALIDATION-END", HTML, re.S).group(0)
    cases = [["ashby", "tekion", "abc", "https://jobs.ashbyhq.com/Tekion/abc"], ["ashby", "tekion", "ABC", "https://jobs.ashbyhq.com/Tekion/abc"],
             ["ashby", "tekion", "abc", "https://jobs.ashbyhq.com/other/abc"], ["greenhouse", "figma", "1", "https://job-boards.greenhouse.io/FIGMA/jobs/1"],
             ["greenhouse", "figma", "1", "https://job-boards.greenhouse.io/figma/jobs/2"]]
    out = json.loads(subprocess.run(["node", "-e", block + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(c => applyOk(c[3], c[0], c[1], c[2]))))"],
                                    capture_output=True, text=True, check=True).stdout)
    assert out == [apply_url_ok(c[0], c[1], c[2], c[3]) for c in cases] == [True, False, False, True, False]


# ================= 4. landing page structure (behaviour was verified in a real browser; see the report)
def test_landing_page_sections_navigation_and_states_exist():
    for s in ("Your first job. Your next chapter.", "Explore by category", "Latest fresher opportunities", "Connected companies",
              "Popular locations", "How it works", "Last refresh", "Data source", "<footer>"):
        assert s in HTML, s
    assert all(f'data-nav="{v}"' in HTML for v in ("home", "jobs", "saved", "companies"))
    assert 'class="bnav"' in HTML and 'aria-label="Mobile"' in HTML                    # bottom navigation
    assert "id=\"fpanel\"" in HTML and "id=\"fbtn\"" in HTML and "aria-modal" in HTML  # filter sidebar / mobile drawer
    assert all(i in HTML for i in ('id="city"', 'id="cat"', 'id="co"', 'id="sort"', 'id="loadmore"', 'id="clearf"'))
    assert "prefers-reduced-motion" in HTML and "ff-saved" in HTML and "POLL_MS" in HTML and "setInterval(poll" in HTML
    assert "innerHTML" not in HTML and "<main" in HTML and len(re.findall(r"<main[\s>]", HTML)) == 1
    assert "Demo jobs (fictional)" in HTML and "Newest verified" in HTML and "Newest posted" in HTML


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("title,want", [
    ("Product Designer Intern", "Design"), ("Data Analyst", "Data & AI"), ("Software Engineer Intern", "Software Engineering"),
    ("Associate SDE", "Software Engineering"), ("Content Intern", "Marketing & Content"), ("Talent Acquisition Intern", "Business & Operations"),
    ("Assistant Manager - Business Finance", "Finance & Accounting"), ("Zookeeper", "Other"),
])
def test_categories_are_derived_from_titles(title, want):
    m = re.search(r"const CATS = \[.*?\n\];\nconst categoryOf = [^\n]*", HTML, re.S).group(0)
    out = subprocess.run(["node", "-e", m + f"\nconsole.log(categoryOf({json.dumps(title)}))"], capture_output=True, text=True, check=True).stdout.strip()
    assert out == want


# ================= 5. per-board verification script
def test_verify_boards_reports_each_board_and_flags_empty_or_broken_ones():
    from scripts.verify_boards import check, verify
    cos = [{"name": "A", "ats": "lever", "id": "a"}, {"name": "B", "ats": "lever", "id": "b"}, {"name": "C", "ats": "lever", "id": "c"}]

    def f(ats, bid):
        if bid == "b":
            return []
        if bid == "c":
            raise RuntimeError("HTTP 404")
        return [lever("1", "Data Intern", hostedUrl="https://jobs.lever.co/a/1")]
    r = {x["id"]: x for x in verify(cos, f)}
    assert r["a"]["ok"] and r["a"]["fresher"] == 1 and r["a"]["bad_url"] == 0
    assert not r["b"]["ok"] and "no vacancies" in r["b"]["error"]
    assert not r["c"]["ok"] and "404" in r["c"]["error"]


def test_publish_workflow_keeps_diagnostics_out_of_the_public_artifact():
    wf = (ROOT / ".github/workflows/publish.yml").read_text()
    assert '--diagnostics "$RUNNER_TEMP/diag/diagnostics.json"' in wf and "name: diagnostics" in wf
    assert "diag" not in re.search(r"cp \"\$F\" _site/live_jobs.json", wf).group(0)

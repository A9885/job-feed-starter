import json
from pathlib import Path
from scripts.verify_programmes import check, site

ROOT = Path(__file__).parent.parent


def got(status=200, final="https://careers.acme.com/in/x", text="Our graduate programme and internships"):
    return lambda u: (status, final, text)


E = {"company": "Acme", "url": "https://careers.acme.com/in/x"}


def test_evidence_based_entry():
    r = check(E, get=got())
    assert r["categories"] == ["graduate", "internship"] and r["geography"] == "India" and r["careers_url"] == E["url"]


def test_rejected_when_no_evidence_wrong_status_other_site_or_not_https():
    assert check(E, get=got(text="We sell shoes")) is None
    assert check(E, get=got(status=404)) is None
    assert check(E, get=got(final="https://evil.example/x")) is None
    assert check({"company": "A", "url": "http://careers.acme.com/"}, get=got()) is None
    assert check({"company": "A", "url": "https://u:p@careers.acme.com/"}, get=got()) is None


def test_global_page_does_not_claim_india():
    r = check({"company": "G", "url": "https://www.google.com/about/careers/"}, get=lambda u: (200, u, "internship"))
    assert r["geography"].startswith("Not disclosed")


def test_site_helper_and_published_file_is_separate_from_vacancies():
    assert site("careers.acme.com") == "acme.com"
    d = json.loads((ROOT / "docs/programmes.json").read_text())
    assert d["programmes"] and all(p["careers_url"].startswith("https://") and p["categories"] for p in d["programmes"])
    live = json.loads((ROOT / "docs/live_jobs.json").read_text())
    assert "programmes" not in live and all(not j["id"].startswith("programme") for j in live["jobs"])


def test_companies_route_always_renders_programmes():
    """Regression: route() called only renderCompanies(), so the directory stayed hidden after Home/Jobs -> Companies once the fetch had finished."""
    html = (ROOT / "docs/index.html").read_text()
    body = html[html.index("function renderCompanies() {"):]
    assert body[:body.index("\n  const d = DS.live")].count("renderProgrammes();") == 1       # first statement, before any early return
    assert "else if (view === 'companies') renderCompanies();" in html                       # the only route entry point

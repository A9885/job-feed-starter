"""Regression tests for the QA audit of d95a7b9. SYNTHETIC inputs unless a real fixture is named."""
import json, os, threading, urllib.request
from datetime import datetime, timezone
import pytest
from jobfeed.feed import load, search, fresher_feed, dedupe, is_fresher
from livefeed.classify import classify
from livefeed.parse import PARSERS, is_india
from livefeed.run import build

T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
T2 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
PREV = {"jobs": [], "sources": [], "last_verified": None}
CO = [{"name": "Acme", "ats": "lever", "id": "acme"}]
FX = os.path.join(os.path.dirname(__file__), "fixtures", "live")


def lv(i, title="Data Intern", loc="Pune", desc="", **kw):
    d = {"id": i, "text": title, "country": "IN", "categories": {"location": loc}, "createdAt": 1790000000000,
         "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": desc}
    d.update(kw)
    return d


def run(items, prev=PREV, now=T1):
    return build(CO, prev, now, lambda a, i: items)


# ---- Phase 1: schema validation / empty vs malformed / never expire on failure
@pytest.mark.parametrize("payload", [{"jobs": "x"}, "html", 7, None, [1, 2, 3], [{"id": 1}], {"jobs": [{"title": "x"}]}])
def test_malformed_lever_response_is_failure_and_keeps_previous(payload):
    co = CO + [{"name": "Beta", "ats": "ashby", "id": "beta"}]
    f = lambda items: (lambda a, i: items if a == "lever" else {"jobs": []})
    first = build(co, PREV, T1, f([lv("a1")]))
    second = build(co, first, T2, f(payload))
    assert second["sources"][0]["status"] == "failed"
    assert [j["id"] for j in second["jobs"]] == ["lever:acme:a1"]


def test_malformed_response_never_expires_jobs():
    co = CO + [{"name": "Beta", "ats": "ashby", "id": "beta"}]
    ok = {"jobs": []}
    first = build(co, PREV, T1, lambda a, i: [lv("a1")] if a == "lever" else ok)
    second = build(co, first, T2, lambda a, i: {"jobs": "garbage"} if a == "lever" else ok)
    assert [j["id"] for j in second["jobs"]] == ["lever:acme:a1"]
    assert next(s for s in second["sources"] if s["id"] == "acme")["status"] == "failed"


def _two(f):
    co = CO + [{"name": "Beta", "ats": "ashby", "id": "beta"}]
    return co, lambda items: (lambda a, i: items if a == "lever" else {"jobs": []})


def _acme(out):
    return next(s for s in out["sources"] if s["id"] == "acme")


@pytest.mark.parametrize("n_items", [1, 2, 7])  # the policy no longer depends on the previous board size
def test_empty_board_needs_three_consecutive_empties_before_expiry(n_items):
    co, f = _two(None)
    items = [lv("a1")] + [lv(f"x{i}", title="Other Role") for i in range(n_items - 1)]
    out = build(co, PREV, T1, f(items))
    for k in (1, 2):  # unconfirmed: kept, stale, flagged, not counted ok
        out = build(co, out, T2, f([]))
        s = _acme(out)
        assert s["status"] == "incomplete" and s["empty_streak"] == k and "unconfirmed" in s["error"]
        assert [j["id"] for j in out["jobs"]] == ["lever:acme:a1"] and out["jobs"][0]["stale"] is True
    out = build(co, out, T2, f([]))  # third consecutive valid empty response: confirmed
    assert out["jobs"] == [] and _acme(out)["status"] == "ok"


def test_non_empty_response_resets_empty_streak():
    co, f = _two(None)
    out = build(co, PREV, T1, f([lv("a1")]))
    out = build(co, out, T2, f([]))
    out = build(co, out, T2, f([lv("a1")]))
    assert _acme(out)["empty_streak"] == 0 and "stale" not in out["jobs"][0]


def test_partially_malformed_response_suspends_expiry():
    co, f = _two(None)
    first = build(co, PREV, T1, f([lv("a1"), lv("a2"), lv("a3")]))
    second = build(co, first, T2, f([lv("a1"), lv("a2"), {"id": "a3"}]))  # a3 now malformed, not removed
    s = _acme(second)
    assert s["status"] == "incomplete" and "malformed" in s["error"]
    got = {j["id"]: j for j in second["jobs"]}
    assert set(got) == {"lever:acme:a1", "lever:acme:a2", "lever:acme:a3"}
    assert got["lever:acme:a3"]["stale"] is True and "stale" not in got["lever:acme:a1"]
    third = build(co, second, T2, f([lv("a1"), lv("a2")]))  # clean response: a3 is authoritatively gone
    assert {j["id"] for j in third["jobs"]} == {"lever:acme:a1", "lever:acme:a2"} and _acme(third)["status"] == "ok"


def test_unverified_jobs_age_out_after_seven_days():
    co, f = _two(None)
    first = build(co, PREV, T1, f([lv("a1")]))
    late = datetime(2026, 12, 20, tzinfo=timezone.utc)
    out = build(co, first, late, lambda a, i: (_ for _ in ()).throw(RuntimeError("down")) if a == "lever" else {"jobs": []})
    assert out["jobs"] == [] and out["stats"]["expired_unverified"] == 1 and _acme(out)["status"] == "failed"


def test_greenhouse_requires_jobs_key_ashby_requires_jobs_list():
    for ats in ("greenhouse", "ashby"):
        for bad in ([], {"jobs": None}, {"data": []}):
            with pytest.raises(ValueError):
                PARSERS[ats](bad)


# ---- closed / expired / filled
@pytest.mark.parametrize("desc", [
    "Data Intern role. This position has been filled.", "We are no longer accepting applications for this role.",
    "This job is closed.", "This vacancy has been filled", "Applications are now closed."])
def test_closed_text_excluded(desc):
    assert classify("Data Intern", desc)[0] == "closed"
    assert run([lv("a1", desc=desc)])["stats"]["excluded_closed"] == 1


def test_ashby_unlisted_and_past_deadline_counted_closed():
    base = json.load(open(os.path.join(FX, "ashby.json")))["jobs"][0]
    res, _ = PARSERS["ashby"]({"jobs": [dict(base, id="u", isListed=False)]})
    assert res == [] and res.closed == 1
    gh = json.load(open(os.path.join(FX, "greenhouse.json")))["jobs"][0]
    res, _ = PARSERS["greenhouse"]({"jobs": [dict(gh, application_deadline="2020-01-01T00:00:00Z")]})
    assert res == [] and res.closed == 1


# ---- demo dedupe
def test_demo_dedupe_no_longer_hides_freshers_behind_non_fresher_dup():
    a = {"company": "X", "title": "Designer", "city": "Pune", "experience": "5+ years", "posted_on": "2026-01-01"}
    b = dict(a, experience="Fresher", posted_on="2026-01-02")
    assert [j["experience"] for j in fresher_feed([a, b])] == ["Fresher"]
    assert [j["experience"] for j in search([a, b])] == ["Fresher"]
    assert len(dedupe([a, b])) == 1  # original dedupe semantics untouched


def test_demo_real_data_surfaces_hidden_freshers():
    jobs = load()
    ids = {j["id"] for j in search(jobs)}
    assert {"J110", "J125", "J141"} <= ids and len(ids) == 176
    assert all(is_fresher(j) for j in search(jobs))


# ---- live dedupe
def test_same_requisition_and_same_canonical_url_collapse():
    a = lv("a1")
    b = lv("a2", hostedUrl="https://JOBS.lever.co/acme/a1?utm_source=x&lever-source=y#top")
    out = run([a, b, a])
    # b's URL names requisition a1, not a2: provenance rejects it; the repeated a1 is a duplicate id
    assert [j["id"] for j in out["jobs"]] == ["lever:acme:a1"]
    assert out["stats"]["duplicates_merged"] == 1 and out["stats"]["skipped_provenance"] == 1


def test_distinct_requisitions_same_title_city_preserved():
    out = run([lv("a1"), lv("a2"), lv("a3", title="data intern")])
    assert len(out["jobs"]) == 3


# ---- classifier
@pytest.mark.parametrize("title,desc,kind", [
    ("Backend Engineer", "This role is not for freshers.", "negated"),
    ("Backend Engineer", "No freshers please. Entry level candidates will not be considered.", "negated"),
    ("Analyst", "Not suitable for entry level candidates", "negated"),
    ("Backend Engineer", "We have 10+ years in business. Freshers welcome.", "fresher"),
    ("Backend Engineer", "Founded 12 years ago. Entry level role.", "fresher"),
    ("Backend Engineer", "For over 8 years we have built payments. Entry level role.", "fresher"),
    ("Backend Engineer", "Our team has 10 years of combined experience. 0-1 years required.", "fresher"),
    ("Backend Engineer", "Requirements: 5 years of experience in Java.", "years"),
    ("Backend Engineer", "You must have at least 3 years of experience.", "years"),
    ("Backend Engineer", "Candidates must be 18+ years of age. Freshers can apply.", "fresher"),
    ("Backend Engineer", "2025 batch graduates can apply.", "fresher"),
    ("Backend Engineer", "Open to recent graduates.", "fresher"),
    ("Backend Engineer", "Final-year students pursuing B.Tech may apply.", "fresher"),
    ("Backend Engineer", "Currently pursuing MBA.", "fresher"),
    ("Backend Engineer", "Completed B.Tech or BCA.", "ambiguous"),
    ("Accounts Executive", "Qualified CA freshers can apply. CA Inter candidates also welcome.", "fresher"),
    ("Article Assistant", "", "fresher"),
    ("Audit Articleship Trainee", "", "fresher"),
    ("Lead Generation Executive", "Freshers welcome.", "fresher"),
    ("Head Start Program Coordinator", "entry level", "fresher"),
    ("Senior Citizen Care Executive", "Freshers can apply", "fresher"),
    ("Lead Generation Intern", "", "fresher"),
    ("Lead Engineer", "freshers welcome", "senior"),
    ("Head of Engineering", "", "senior"),
    ("Engineering Manager", "entry level", "senior"),
    ("Lead Generation Executive", "", "nosignal"),
])
def test_classifier_regressions(title, desc, kind):
    assert classify(title, desc)[0] == kind


# ---- India detection / multi-city
def test_explicit_country_beats_city_token():
    assert not is_india("Hyderabad, Pakistan")
    assert not is_india("Delhi, USA")
    assert is_india("Bengaluru, India") and not is_india("Indiana, USA")
    j = lv("a1", loc="Hyderabad", country="PK")
    assert run([j])["jobs"] == []
    gh = {"id": 1, "title": "Intern", "absolute_url": "https://job-boards.greenhouse.io/x/jobs/1",
          "location": {"name": "Hyderabad, Pakistan"}}
    assert PARSERS["greenhouse"]({"jobs": [gh]})[0] == []
    ash = {"id": "z", "title": "Intern", "location": "Delhi", "isListed": True, "jobUrl": "https://jobs.ashbyhq.com/b/z",
           "address": {"postalAddress": {"addressCountry": "United States"}}}
    assert PARSERS["ashby"]({"jobs": [ash]})[0] == []


def test_multi_city_one_requisition():
    out = run([lv("a1", loc="Bengaluru", categories={"location": "Bengaluru", "allLocations": ["Bengaluru", "Pune", "Hyderabad"]})])
    (j,) = out["jobs"]
    assert j["cities"] == ["Bengaluru", "Pune", "Hyderabad"] and j["city"] == "Bengaluru" and j["country"] == "IN"
    ash = {"id": "z", "title": "Intern", "location": "Mumbai, India", "isListed": True, "jobUrl": "https://jobs.ashbyhq.com/b/z",
           "secondaryLocations": [{"location": "Pune, India"}, {"location": "London, UK"}]}
    (p,), _ = PARSERS["ashby"]({"jobs": [ash]})
    assert p["cities"] == ["Mumbai", "Pune"]
    gh = {"id": 1, "title": "Intern", "absolute_url": "https://job-boards.greenhouse.io/x/jobs/1",
          "location": {"name": "Bengaluru; Pune; Hyderabad"}}
    (g,), _ = PARSERS["greenhouse"]({"jobs": [gh]})
    assert g["cities"] == ["Bengaluru", "Pune", "Hyderabad"]


def test_untrusted_apply_host_dropped():
    out = run([lv("a1", hostedUrl="https://evil.example.com/x")])
    assert out["jobs"] == [] and out["stats"]["skipped_malformed"] == 1


def test_schema_v2_shape():
    out = run([lv("a1")])
    assert out["schema"] == 2 and out["jobs"][0]["cities"] == ["Pune"]


# ---- /version
@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123def")
    from http.server import ThreadingHTTPServer
    from jobfeed import server as S
    srv = ThreadingHTTPServer(("127.0.0.1", 0), S.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(base, path):
    with urllib.request.urlopen(base + path) as r:
        return r.status, json.loads(r.read())


def test_version_and_health_endpoints(server):
    st, v = get(server, "/version")
    assert st == 200 and v["commit"] == "abc123def" and v["status"] == "ok"
    assert v["dataset"] == "fictional-demo" and v["jobs"] == 325 and v["started_at"].endswith("Z")
    assert get(server, "/health") == (200, {"status": "ok"})
    assert len(get(server, "/jobs?city=Pune&q=analyst")[1]) >= 1


def test_version_unknown_without_env(monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    from jobfeed.server import version_info
    assert version_info()["commit"] == "unknown"


@pytest.mark.parametrize("url", ["https://jobs.lever.co:abc/x", "https://[x/y", "https://u:p@jobs.lever.co/x"])
def test_garbage_apply_url_skips_entry_not_board(url):
    out = run([lv("a1"), lv("a2"), lv("a3"), lv("a4", hostedUrl=url)])
    assert len(out["jobs"]) == 4 - 1 and out["sources"][0]["status"] == "ok"

import json, os
from datetime import datetime, timezone
import pytest
from livefeed.run import build, main, load_previous

KEYS = {"id", "company", "title", "city", "location", "source", "experience", "experience_ambiguous",
        "apply_url", "posted_at", "first_seen", "last_verified", "cities", "country"}
T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
T2 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
CO = [{"name": "Acme", "ats": "lever", "id": "acme"}, {"name": "Beta", "ats": "ashby", "id": "beta"}]


def lever(*items):  # SYNTHETIC lever payload builder
    return [{"id": i, "text": t, "country": "IN", "categories": {"location": loc}, "createdAt": 1790000000000 + n,
             "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": d}
            for n, (i, t, loc, d) in enumerate(items)]


def ashby(*items):
    return {"jobs": [{"id": i, "title": t, "location": "Pune, India", "publishedAt": None, "isListed": True,
                      "jobUrl": f"https://jobs.ashbyhq.com/beta/{i}", "descriptionPlain": ""} for i, t in items]}


def fetcher(acme, beta):
    def f(ats, i):
        r = acme if ats == "lever" else beta
        if isinstance(r, Exception):
            raise r
        return r
    return f


PREV = {"jobs": [], "sources": [], "last_verified": None}


def test_contract_shape_and_dedupe_and_sort():
    acme = lever(("a1", "Data Intern", "Bangalore", ""), ("a2", "data intern", "Bengaluru", ""),
                 ("a3", "Eng", "Pune", "nothing"), ("a4", "Ops Associate", "Delhi", ""))
    out = build(CO, PREV, T1, fetcher(acme, ashby(("b1", "Platform Intern"))))
    assert set(out) == {"schema", "policy", "generated_at", "last_verified", "last_attempt", "sources", "totals", "stats", "jobs"}
    assert out["generated_at"] == "2026-12-08T10:00:00Z"
    for j in out["jobs"]:
        assert KEYS <= set(j) <= KEYS | {"states", "work_mode", "employment_type", "category"} and j["work_mode"] in ("remote", "hybrid", "onsite", "unknown") and j["apply_url"].startswith("https://")
    titles = [j["title"] for j in out["jobs"]]
    assert len(titles) == 3 and "Eng" not in titles and "Ops Associate" not in titles  # no-signal and (strict feed) ambiguous removed
    t = out["totals"]
    assert (t["jobs"], t["fresher"], t["ambiguous"], t["sources_ok"]) == (3, 3, 0, 2)
    assert t["by_source"] == {"greenhouse": 0, "lever": 2, "ashby": 1}
    assert out["stats"]["excluded_ambiguous"] == 1
    assert out["stats"]["excluded_no_signal"] == 1
    assert {s["company"]: s["count"] for s in out["sources"]} == {"Acme": 2, "Beta": 1}


def test_expiry_and_first_seen_kept():
    first = build(CO, PREV, T1, fetcher(lever(("a1", "Data Intern", "Pune", ""), ("a2", "Ops Intern", "Pune", "")), ashby()))
    second = build(CO, first, T2, fetcher(lever(("a1", "Data Intern", "Pune", "")), ashby()))
    assert [j["id"] for j in second["jobs"]] == ["lever:acme:a1"]  # a2 expired -> dropped
    j = second["jobs"][0]
    assert j["first_seen"] == "2026-12-08T10:00:00Z" and j["last_verified"] == "2026-12-09T10:00:00Z"


def test_failure_preserves_previous_jobs_and_last_ok():
    first = build(CO, PREV, T1, fetcher(lever(("a1", "Data Intern", "Pune", "")), ashby(("b1", "Platform Intern"))))
    second = build(CO, first, T2, fetcher(RuntimeError("HTTP 503"), ashby(("b2", "Other Intern"))))
    ids = {j["id"] for j in second["jobs"]}
    assert ids == {"lever:acme:a1", "ashby:beta:b2"}
    kept = next(j for j in second["jobs"] if j["id"] == "lever:acme:a1")
    assert kept["last_verified"] == "2026-12-08T10:00:00Z"  # frozen
    s = next(s for s in second["sources"] if s["id"] == "acme")
    assert s["status"] == "failed" and "503" in s["error"] and s["last_ok"] == "2026-12-08T10:00:00Z"
    assert second["totals"]["sources_failed"] == 1


def test_bad_shape_counts_as_failure():
    out = build(CO, PREV, T1, fetcher({"weird": 1}, ashby(("b1", "X Intern"))))
    s = next(s for s in out["sources"] if s["id"] == "acme")
    assert s["status"] == "failed" and s["last_ok"] is None


def test_all_fail_leaves_file_untouched(tmp_path):
    out = tmp_path / "live.json"
    out.write_text('{"keep": "me"}')
    comp = tmp_path / "c.json"
    comp.write_text(json.dumps(CO))
    rc = main(["--out", str(out), "--companies", str(comp)], now=T1,
              fetch=fetcher(RuntimeError("x"), RuntimeError("y")))
    assert rc == 1 and out.read_text() == '{"keep": "me"}'
    assert os.listdir(tmp_path).count("live.json") == 1 and len(os.listdir(tmp_path)) == 2


def test_main_writes_atomically_and_reloads(tmp_path):
    out = tmp_path / "live.json"
    comp = tmp_path / "c.json"
    comp.write_text(json.dumps(CO))
    f = fetcher(lever(("a1", "Data Intern", "Pune", "")), ashby())
    assert main(["--out", str(out), "--companies", str(comp)], now=T1, fetch=f) == 0
    assert sorted(os.listdir(tmp_path)) == ["c.json", "live.json"]  # no temp files left
    assert load_previous(str(out))["jobs"][0]["id"] == "lever:acme:a1"


def test_load_previous_invalid(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("not json")
    assert load_previous(str(p))["jobs"] == [] and load_previous(str(tmp_path / "none"))["jobs"] == []


def test_bad_company_entry_rejected():
    with pytest.raises(ValueError):
        build([{"name": "X", "ats": "lever", "id": "../evil"}], PREV, T1, fetcher([], {}))


def test_load_previous_drops_malformed_jobs(tmp_path):  # SYNTHETIC malformed file
    from livefeed.run import load_previous
    p = tmp_path / "o.json"
    p.write_text('{"schema":1,"sources":[],"jobs":[{"id":"x"},"junk"]}')
    assert load_previous(str(p))["jobs"] == []

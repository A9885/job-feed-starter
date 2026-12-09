"""SmartRecruiters adapter: deterministic parser, provenance, pagination/detail fetch (injected transport, no network)."""
import json
import pytest
from livefeed import fetch as F
from livefeed.parse import PARSERS
from livefeed.provenance import apply_url_ok
from livefeed.classify import classify


def posting(i="744000165995918", name="Graduate Engineer Trainee", city="Pune", country="in", level="entry_level", active=True, desc="Freshers welcome.",
            url=None, remote=False, hybrid=False):
    return {"id": i, "name": name, "releasedDate": "2026-12-08T10:00:00.000Z", "experienceLevel": {"id": level},
            "typeOfEmployment": {"label": "Full-time"}, "function": {"label": "Engineering"},
            "location": {"city": city, "country": country, "remote": remote, "hybrid": hybrid, "fullLocation": f"{city}, , India"},
            "_detail": {"active": active, "postingUrl": url or f"https://jobs.smartrecruiters.com/Acme/{i}-graduate-engineer-trainee",
                        "jobAd": {"sections": {"jobDescription": {"text": "<p>" + desc + "</p>"}}}}}


def parse(*ps, truncated=0):
    return PARSERS["smartrecruiters"]({"content": list(ps), "totalFound": len(ps), "truncated": truncated})[0]


def test_published_posting_carries_official_url_and_v3_fields():
    j = parse(posting())[0]
    assert j["cities"] == ["Pune"] and j["states"] == ["Maharashtra"] and j["work_mode"] == "unknown"
    assert j["employment_type"] == "Full-time" and j["category"] == "Engineering"
    assert apply_url_ok("smartrecruiters", "Acme", j["native_id"], j["apply_url"])
    assert classify(j["title"], j["desc"])[0] == "fresher"


def test_remote_and_hybrid_flags_are_the_sources_own():
    assert parse(posting(remote=True))[0]["work_mode"] == "remote" and parse(posting(hybrid=True))[0]["work_mode"] == "hybrid"


def test_inactive_posting_is_closed_not_published():
    r = parse(posting(active=False))
    assert list(r) == [] and r.closed == 1 and "744000165995918" in r.closed_ids


def test_posting_without_detail_is_not_published_but_not_bad():
    p = posting(); del p["_detail"]
    r = parse(p)
    assert list(r) == [] and r.bad == 0


def test_non_india_location_is_dropped_and_conflict_flagged():
    assert list(parse(posting(city="Austin", country="us"))) == []
    assert list(parse(posting(city="Hyderabad", country="pk"))) == []


def test_truncated_response_is_marked_incomplete():
    assert parse(posting(), truncated=3).bad == 3


def test_untrusted_or_foreign_url_is_rejected():
    assert list(parse(posting(url="https://evil.example/Acme/744000165995918-x"))) == []
    j = parse(posting(url="https://jobs.smartrecruiters.com/Other/744000165995918-x"))[0]
    assert not apply_url_ok("smartrecruiters", "Acme", j["native_id"], j["apply_url"])


@pytest.mark.parametrize("url,ok", [("https://jobs.smartrecruiters.com/Acme/42", True), ("https://jobs.smartrecruiters.com/acme/42-slug", True),
                                    ("https://jobs.smartrecruiters.com/Acme/420", False), ("https://jobs.smartrecruiters.com/Acme/42/x", False),
                                    ("http://jobs.smartrecruiters.com/Acme/42", False), ("https://jobs.smartrecruiters.com/Acme/42-a%2Fb", False)])
def test_provenance(url, ok):
    assert apply_url_ok("smartrecruiters", "Acme", "42", url) is ok


def test_fetch_paginates_and_fetches_details_only_for_promising_postings(monkeypatch):
    calls = []
    def fake(ats, board, url=None, **kw):
        calls.append(url)
        if "/postings/" in url:
            return {"active": True, "postingUrl": "https://jobs.smartrecruiters.com/Acme/1", "jobAd": {"sections": {}}}
        off = int(url.rsplit("offset=", 1)[1])
        rows = [{"id": str(100 + off + i), "name": "Senior Director" if i else "Intern", "experienceLevel": {"id": "executive"}} for i in range(2)]
        return {"content": rows, "totalFound": 4, "limit": 100}
    monkeypatch.setattr(F, "fetch_json", fake)
    out = F._fetch_sr("Acme")
    assert len(out["content"]) == 4 and out["truncated"] == 0
    assert sum("/postings/" in c for c in calls) == 2          # the two "Intern" titles only
    assert sum("offset=" in c and "/postings/" not in c for c in calls) == 2


def test_bad_company_id_is_rejected_before_any_request():
    with pytest.raises(ValueError):
        F._fetch_sr("../evil")


@pytest.mark.parametrize("raw,want", [("FullTime", "Full-time"), ("Full time", "Full-time"), ("Full-time Employment", "Full-time"), ("Intern", "Internship"),
                                      ("Part Time", "Part-time"), ("Trainee", "Trainee"), ("Fixed Term", "Contract")])
def test_employment_type_variants_unified_unknown_kept(raw, want):
    p = posting(); p["typeOfEmployment"] = {"label": raw}
    assert parse(p)[0]["employment_type"] == want

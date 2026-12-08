"""Final two release blockers: (1) closure evidence is independent of publication validation, (2) every experience
expression is judged by its own modifier. Deterministic, synthetic data."""
from datetime import datetime, timedelta, timezone
import pytest
from livefeed.classify import classify
from livefeed.parse import PARSERS
from livefeed.run import build

T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
T2 = T1 + timedelta(minutes=30)
T3 = T2 + timedelta(minutes=30)
PREV = {"jobs": [], "sources": [], "last_verified": None}
FILLED = "This position has been filled."
CO = {"ashby": {"name": "Beta", "ats": "ashby", "id": "beta"}, "lever": {"name": "Acme", "ats": "lever", "id": "acme"},
      "greenhouse": {"name": "Gamma", "ats": "greenhouse", "id": "gamma"}}


# ---- record builders: open() is a valid published vacancy; closed() is a CONFIRMED closed one with publication field `broken`
def open_rec(ats, i):
    if ats == "ashby":
        return {"id": i, "title": "Data Intern", "location": "Pune", "isListed": True, "descriptionPlain": "",
                "jobUrl": f"https://jobs.ashbyhq.com/beta/{i}", "applyUrl": f"https://jobs.ashbyhq.com/beta/{i}"}
    if ats == "lever":
        return {"id": i, "text": "Data Intern", "country": "IN", "categories": {"location": "Pune"}, "createdAt": 1790000000000,
                "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": ""}
    return {"id": i, "title": "Data Intern", "location": {"name": "Pune"}, "offices": [], "content": "",
            "absolute_url": f"https://job-boards.eu.greenhouse.io/gamma/jobs/{i}", "first_published": "2026-12-01T00:00:00Z"}


URL = {"ashby": ("jobUrl", "applyUrl"), "lever": ("hostedUrl", "applyUrl"), "greenhouse": ("absolute_url",)}
LOC = {"ashby": ("location",), "lever": ("categories",), "greenhouse": ("location", "offices")}
TEXT = {"ashby": "descriptionPlain", "lever": "descriptionPlain", "greenhouse": "content"}
TITLE = {"ashby": "title", "lever": "text", "greenhouse": "title"}


def closed_rec(ats, i, broken):
    r = open_rec(ats, i)
    if ats == "greenhouse" and broken != "text":
        r["application_deadline"] = "2020-01-01T00:00:00Z"        # structural closure
    elif ats == "ashby" and broken != "text":
        r["isListed"] = False
    else:
        r[TEXT[ats]] = FILLED                                      # textual closure
    if broken == "null_url":
        for k in URL[ats]:
            r[k] = None
    elif broken == "missing_url":
        for k in URL[ats]:
            r.pop(k, None)
    elif broken == "invalid_url":
        for k in URL[ats]:
            r[k] = "javascript:alert(1)"
    elif broken == "untrusted_url":
        for k in URL[ats]:
            r[k] = "https://evil.example/x"
    elif broken == "missing_location":
        for k in LOC[ats]:
            r.pop(k, None)
    elif broken == "malformed_optional":
        r.update({"secondaryLocations": 5, "offices": "x", "lists": 7, "address": "x", "categories": {"allLocations": 3, "location": "Pune"},
                  "additionalPlain": {"a": 1}, "descriptionHtml": 5, "first_published": {"x": 1}, "createdAt": "never"})
        if ats == "greenhouse":
            r["location"] = "not-a-dict"
    elif broken == "missing_title":
        r.pop(TITLE[ats], None)
    return r


def go(ats, items, prev=PREV, now=T1):
    def f(a, i):
        if isinstance(items, Exception):
            raise items
        return {"jobs": items} if a in ("ashby", "greenhouse") else items
    return build([CO[ats]], prev, now, f)


ids = lambda out: {j["id"] for j in out["jobs"]}
KEY = lambda ats, i: f"{ats}:{CO[ats]['id']}:{i}"
BROKEN = ["null_url", "missing_url", "invalid_url", "untrusted_url", "missing_location", "malformed_optional", "missing_title"]


@pytest.mark.parametrize("ats", ["ashby", "lever", "greenhouse"])
@pytest.mark.parametrize("broken", BROKEN + ["text"])
def test_confirmed_closure_survives_invalid_publication_fields(ats, broken):
    first = go(ats, [open_rec(ats, "A"), open_rec(ats, "B")])
    assert {KEY(ats, "A"), KEY(ats, "B")} <= ids(first)
    # Stage A: the closed record is recognised from its id + status alone; A is gone, B (merely missing context) stays
    second = go(ats, [closed_rec(ats, "A", broken), open_rec(ats, "B")], first, T2)
    assert KEY(ats, "A") not in ids(second) and KEY(ats, "B") in ids(second)
    # the closed record is a known status, not a malformed one: the board is NOT downgraded to incomplete because of it
    assert second["sources"][0]["status"] == "ok"
    # an open duplicate with the same requisition id cannot resurrect it, in either order, on a fresh run too
    for pair in ([closed_rec(ats, "A", broken), open_rec(ats, "A")], [open_rec(ats, "A"), closed_rec(ats, "A", broken)]):
        assert KEY(ats, "A") not in ids(go(ats, pair, first, T2)) and KEY(ats, "A") not in ids(go(ats, pair))
    # a later failed refresh cannot bring it back
    third = go(ats, RuntimeError("down"), second, T3)
    assert KEY(ats, "A") not in ids(third)
    # nor can an incomplete response (another row malformed)
    fourth = go(ats, [open_rec(ats, "B"), None], second, T3)
    assert KEY(ats, "A") not in ids(fourth)


@pytest.mark.parametrize("ats", ["ashby", "lever", "greenhouse"])
def test_closure_evidence_is_extracted_even_when_every_other_field_is_garbage(ats):
    res, _ = PARSERS[ats]({"jobs": [{"id": "A", TEXT[ats]: FILLED, "junk": object}]} if ats != "lever" else [{"id": "A", TEXT[ats]: FILLED}])
    assert res.closed_ids == {"A"} and res.bad == 0 and list(res) == []


def test_record_without_an_id_cannot_close_anything():
    res, _ = PARSERS["ashby"]({"jobs": [{"title": "x", "descriptionPlain": FILLED}, {"id": "ok", "title": "t", "location": "Pune",
                                "jobUrl": "https://jobs.ashbyhq.com/b/ok", "applyUrl": "https://jobs.ashbyhq.com/b/ok"}]})
    assert res.closed_ids == set() and res.bad == 1


def test_an_open_record_with_invalid_fields_is_still_incomplete_not_closed():
    first = go("ashby", [open_rec("ashby", "A")])
    bad = open_rec("ashby", "A")
    bad["applyUrl"] = bad["jobUrl"] = None
    second = go("ashby", [bad, open_rec("ashby", "B")], first, T2)
    assert second["sources"][0]["status"] == "incomplete" and KEY("ashby", "A") in ids(second)   # kept stale, not dropped


# ---- 2. each experience expression owns its modifier
NEG, REQ2, PREF3 = "3 years not required", "2 years of experience required", "3 years preferred"
SEPS = [" and ", ", but ", ", ", "; ", ". ", ", however, ", " but "]


@pytest.mark.parametrize("sep", SEPS)
@pytest.mark.parametrize("a,b", [(NEG, REQ2), (REQ2, NEG), (REQ2 + " ", PREF3), (PREF3, REQ2)])
def test_negated_or_preferred_expression_does_not_cancel_a_required_one(a, b, sep):
    desc = f"{a.strip()}{sep}{b}."
    assert classify("Data Intern", desc)[0] == "years", desc          # mandatory 2 years overrides the intern title
    assert classify("Analyst", "Freshers welcome. " + desc)[0] == "years", desc


@pytest.mark.parametrize("desc", [
    "3 years not required and 2 years of experience required.", "3 years not required, but 2 years required.",
    "2 years required and 3 years preferred.", "3 years preferred and 2 years required."])
def test_the_exact_required_cases(desc):
    assert classify("Data Intern", desc)[0] == "years"


@pytest.mark.parametrize("desc", [
    "3 years of experience is not required.", "3 years not required and 4 years not required.",
    "3 years preferred and 4 years preferred.", "3 years of experience is a plus, 4 years is a bonus.",
    "No experience required, though 3 years preferred.", "3 years not required; 5 years preferred."])
def test_only_negated_or_preferred_experience_keeps_the_fresher(desc):
    assert classify("Data Intern", desc)[0] == "fresher", desc


def test_unresolvable_conflict_is_ambiguous_not_confirmed():
    assert classify("Data Intern", "Minimum 3 years of experience is not required.")[0] == "ambiguous"
    assert classify("Analyst", "Freshers welcome. Minimum 3 years of experience is not required.")[0] == "ambiguous"
    assert classify("Data Intern", "3+ years of experience.")[0] == "ambiguous"       # unmarked: not clearly required


def test_months_and_decimals_follow_the_same_per_expression_rule():
    assert classify("Analyst", "Freshers welcome. 3 years not required and 18 months of experience required.")[0] == "ambiguous"
    assert classify("Data Intern", "1.5 years not required and 3 years of experience required.")[0] == "years"


@pytest.mark.parametrize("desc", ["Qualified CA - Fresher. Newly qualified Chartered Accountant (ICAI).",
                                  "Qualified CA fresher. 5 years of experience not required and CA is required.",
                                  "Qualified CA fresher, 4 years preferred; 5 years not required."])
def test_qualified_ca_freshers_unchanged(desc):
    assert classify("Assistant Manager - Finance", desc)[0] == "fresher"

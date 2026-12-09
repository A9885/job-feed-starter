"""Qualification kinds: required / preferred / alternative / unspecified. Real wording from the postings flagged by independent QA."""
import json
import pytest
from livefeed.classify import classify, qualification, qualifications as Q

# excerpts copied from the live Lever/Greenhouse postings QA named
PAYTM = ("Required Qualifications Pursuing or recently completed a Bachelor’s or Master’s degree (MBA/PGDM in Human Resources or related fields preferred). "
         "Strong written and verbal communication skills.")
PAYTM2 = "Requirements Currently pursuing or recently completed a Bachelor's or Master's degree (MBA/PGDM in HR preferred) Strong written and verbal communication skills."
ZETA = ("Experience and Qualifications Should be proficient with G suite tools Masters/MBA degree in Psychology/ Human Resources or a related field is preferred "
        "Equal Opportunity Zeta is an equal opportunity employer")
CLOUDSEK = ("expanding your knowledge in this domain.(Mandatory) Qualifications: Bachelors degree in Technology (B.Tech) or any other graduation. "
            "Preference will be given to candidates with a background or strong aptitude towards Cyber Security . No part-time applications")
HEVO = "Candidate Persona: . 0-1 years in software development, ideally with internships. . B Tech in Computer Science or equivalent from a reputed college."
MEESHO = ("About the Team The BizFin team at Meesho comprises professionals from Big 4. The team includes Chartered Accountants, business specialists, and former bankers. "
          "What you will need Ability to deal with ambiguity and ever-changing needs. Strong analytical rigour. Qualified CA Fresher from 2025/2026 batch. About us Welcome to Meesho")


def by_kind(title, desc):
    return {x["kind"]: x["text"] for x in Q(title, desc)}


@pytest.mark.parametrize("desc", [PAYTM, PAYTM2])
def test_paytm_generic_degree_is_required_mba_is_only_preferred(desc):
    k = by_kind("Intern - Talent Acquisition", desc)
    assert k == {"alternative": k["alternative"], "preferred": "MBA/PGDM"}
    assert "Bachelor" in k["alternative"] and "Master" in k["alternative"] and "MBA" not in k["alternative"]


def test_zeta_masters_mba_is_preferred_never_required():
    k = by_kind("Intern - People Partner", ZETA)
    assert k == {"preferred": "Masters/MBA"}


def test_cloudsek_keeps_the_alternative_graduation():
    k = by_kind("Product Specialist - Intern", CLOUDSEK)
    assert k == {"alternative": "Bachelors degree in Technology (B.Tech) or any other graduation"}


def test_hevo_or_equivalent_is_preserved_and_trailing_prose_is_cut():
    assert by_kind("SDE I", HEVO) == {"alternative": "B Tech in Computer Science or equivalent"}


def test_meesho_team_prose_is_not_a_requirement_but_the_stated_one_is():
    assert by_kind("Assistant Manager - Business Finance | CA pass -out 2026", MEESHO) == {"required": "Qualified CA"}
    assert Q("Analyst", "The team includes Chartered Accountants, business specialists, and former bankers.") == []


@pytest.mark.parametrize("desc,want", [
    ("MBA preferred.", {"preferred": "MBA"}),
    ("An MBA is a plus.", {"preferred": "MBA"}),
    ("Bachelor's degree or equivalent experience.", {"alternative": "Bachelor's degree or equivalent experience"}),
    ("Bachelor's degree required, MBA preferred.", {"required": "Bachelor's degree", "preferred": "MBA"}),
    ("Must hold a B.Tech degree.", {"required": "B.Tech"}),
    ("Qualified CA - Fresher.", {"unspecified": "Qualified CA"}),
    ("Newly qualified CA preferred. Freshers welcome.", {"preferred": "Qualified CA"}),
])
def test_kinds(desc, want):
    assert by_kind("Analyst", desc) == want


def test_a_bare_list_of_degrees_is_never_mandatory():
    assert by_kind("Analyst", "Candidates from B.Tech, BCA, MCA or MBA backgrounds are welcome.") == {"unspecified": "B.Tech, BCA, MCA or MBA"}
    assert by_kind("Analyst", "Required: B.Tech, BCA, MCA or MBA.") == {"alternative": "B.Tech, BCA, MCA or MBA"}   # a stated list is any-of, not all-of


def test_nothing_is_invented():
    assert Q("Intern", "We are in California (ca).") == [] and Q("Intern", "") == [] and Q(None, None) == []
    assert qualification("Intern", "MBA preferred.") == "Preferred: MBA"
    assert qualification("Intern", "We are in California (ca).") is None


def test_classification_is_unchanged_by_qualifications():
    assert classify("Intern - Talent Acquisition", PAYTM)[0] in {"fresher", "nosignal"}  # eligibility logic is independent of qualification wording
    assert classify("Assistant Manager - Finance", "Fresher. 4+ years experience required. MBA preferred.")[0] == "years"


def test_published_job_carries_kinds_not_the_legacy_string():
    src = open("livefeed/run.py").read()
    assert 'extra["qualifications"] = quals' in src and 'extra["qualification"]' not in src


def test_frontend_labels_each_kind_and_stays_neutral_for_legacy_snapshots():
    html = open("docs/index.html").read()
    assert "preferred: 'Preferred'" in html and "required: 'Requires'" in html and "'Qualification: ' + j.qualification" in html
    assert "'Requires: ' + j.qualification" not in html


@pytest.mark.parametrize("desc,want", [
    ("MBA is not required.", {"unspecified": "MBA"}),
    ("MBA is optional.", {"unspecified": "MBA"}),
    ("No MBA required.", {"unspecified": "MBA"}),
    ("MBA is not mandatory.", {"unspecified": "MBA"}),
    ("MBA is preferred but not required.", {"preferred": "MBA"}),
    ("MBA is not required but preferred.", {"preferred": "MBA"}),
    ("Candidates without an MBA are welcome.", {}),
    ("Bachelor's degree required; MBA not required.", {"required": "Bachelor's degree", "unspecified": "MBA"}),
    ("Bachelor's degree required, MBA not required.", {"required": "Bachelor's degree", "unspecified": "MBA"}),
    ("Qualified CA required, no MBA required.", {"required": "Qualified CA", "unspecified": "MBA"}),
    ("Qualified CA required and an MBA isn't required.", {"required": "Qualified CA", "unspecified": "MBA"}),
    ("Requirements: Bachelor's degree (MBA not required).", {"required": "Bachelor's degree", "unspecified": "MBA"}),
    ("Qualified CA required.", {"required": "Qualified CA"}),
    ("Bachelor's degree or equivalent qualification accepted.", {"alternative": "Bachelor's degree or equivalent qualification"}),
    ("Without prior experience, Bachelor's degree required.", {"required": "Bachelor's degree"}),    # an unrelated 'without' must not suppress a real requirement
])
def test_negation_is_scoped_to_its_own_qualification_clause(desc, want):
    assert by_kind("Analyst", desc) == want


def test_negation_never_reaches_the_neutral_summary_as_a_requirement():
    assert qualification("Intern", "MBA is not required.") == "Mentioned, not stated as a requirement: MBA"
    assert "Requires" not in qualification("Intern", "No MBA required.")


def _built(descs):
    """Ingestion end to end: raw Lever postings -> build() -> published jobs, then the strict snapshot validator."""
    import sys
    from datetime import datetime, timezone
    from pathlib import Path
    from livefeed.run import build
    sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
    import validate_snapshot as vs
    items = [{"id": f"q{n}", "text": "Marketing Intern", "country": "IN", "categories": {"location": "Pune"}, "createdAt": 1790000000000 + n,
              "hostedUrl": f"https://jobs.lever.co/acme/q{n}", "descriptionPlain": "Freshers welcome. " + d} for n, d in enumerate(descs)]
    now = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
    out = build([{"name": "Acme", "ats": "lever", "id": "acme"}], {"jobs": [], "sources": [], "last_verified": None}, now, lambda a, i: items)
    return out, vs.check(out, now=now)


def test_ingestion_publishes_scoped_kinds_and_the_snapshot_validates():
    out, errors = _built(["MBA is not required.", "Bachelor's degree required; MBA not required.", "MBA preferred.", "Qualified CA required."])
    assert errors == []
    got = {j["id"]: j["qualifications"] for j in out["jobs"]}
    assert got["lever:acme:q0"] == [{"kind": "unspecified", "text": "MBA"}]
    assert got["lever:acme:q1"] == [{"kind": "required", "text": "Bachelor's degree"}, {"kind": "unspecified", "text": "MBA"}]
    assert got["lever:acme:q2"] == [{"kind": "preferred", "text": "MBA"}]
    assert got["lever:acme:q3"] == [{"kind": "required", "text": "Qualified CA"}]
    assert all("qualification" not in j for j in out["jobs"])


@pytest.mark.parametrize("desc,want", [
    ("MBA is not a prerequisite.", {"unspecified": "MBA"}),
    ("An MBA is not a pre-requisite.", {"unspecified": "MBA"}),
    ("No MBA prerequisite.", {"unspecified": "MBA"}),
    ("MBA is not a must.", {"unspecified": "MBA"}),
    ("MBA isn't a requirement.", {"unspecified": "MBA"}),
    ("MBA is not necessary.", {"unspecified": "MBA"}),
    ("MBA is not an eligibility criterion.", {"unspecified": "MBA"}),
    ("Does not require an MBA.", {"unspecified": "MBA"}),
    ("There is no requirement for an MBA.", {"unspecified": "MBA"}),
    ("No MBA is required.", {"unspecified": "MBA"}),
    ("MBA (not required)", {"unspecified": "MBA"}),
    ("An MBA is not strictly necessary but preferred.", {"preferred": "MBA"}),
    ("Bachelor's degree required, MBA is not a prerequisite.", {"required": "Bachelor's degree", "unspecified": "MBA"}),
    ("Qualified CA is a prerequisite; MBA is not a prerequisite.", {"required": "Qualified CA", "unspecified": "MBA"}),
    ("Qualified CA required, MBA doesn't matter.", {"required": "Qualified CA", "unspecified": "MBA"}),      # unclear clause: neutral, never required
    ("Bachelor's degree required, MBA preferred.", {"required": "Bachelor's degree", "preferred": "MBA"}),
    ("MBA is a prerequisite.", {"required": "MBA"}),                                                          # a real prerequisite still counts
    ("Pre-requisite: Bachelor's degree.", {"required": "Bachelor's degree"}),
])
def test_prerequisite_and_other_negation_phrasings(desc, want):
    assert by_kind("Analyst", desc) == want


@pytest.mark.parametrize("text,want", [
    ("An MBA is neither required nor preferred.", [("unspecified", "MBA")]),
    ("An MBA is not a formal eligibility prerequisite.", [("unspecified", "MBA")]),
    ("MBA is not an absolute requirement.", [("unspecified", "MBA")]),
    ("MBA is not strictly necessary.", [("unspecified", "MBA")]),
    ("An MBA is not a mandatory qualification.", [("unspecified", "MBA")]),
    ("Bachelor's degree required; MBA is neither required nor preferred.", [("required", "Bachelor's degree"), ("unspecified", "MBA")]),
    ("Qualified CA is mandatory.", [("required", "Qualified CA")]),
    ("MBA is preferred but not required.", [("preferred", "MBA")]),
    ("MBA is neither mandatory nor a formal requirement.", [("unspecified", "MBA")]),
])
def test_conservative_negation_release_blockers(text, want):
    from livefeed.classify import qualifications
    assert [(x["kind"], x["text"]) for x in qualifications("Analyst", text)] == want

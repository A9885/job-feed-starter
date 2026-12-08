"""Last two defects: Lever HTML closure evidence, and contract wording vs mandatory experience."""
from datetime import datetime, timedelta, timezone
import pytest
from livefeed.classify import classify
from livefeed.parse import PARSERS
from livefeed.run import build

T1 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
T2 = T1 + timedelta(minutes=30)
T3 = T2 + timedelta(minutes=30)
PREV = {"jobs": [], "sources": [], "last_verified": None}
CO = [{"name": "Acme", "ats": "lever", "id": "acme"}]


def lever(i, **kw):
    d = {"id": i, "text": "Data Intern", "country": "IN", "categories": {"location": "Pune"}, "createdAt": 1790000000000,
         "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": ""}
    d.update(kw)
    return d


def run(items, prev=PREV, now=T1):
    def f(a, i):
        if isinstance(items, Exception):
            raise items
        return items
    return build(CO, prev, now, f)


ids = lambda out: {j["id"] for j in out["jobs"]}
A, B = "lever:acme:A", "lever:acme:B"


# ---- 1. Lever HTML description closure
def filled_html(**kw):
    """The audit's fixture: same id, null Apply URL, NO descriptionPlain, HTML description only."""
    r = lever("A", hostedUrl=None, applyUrl=None, description="<p>This position has been filled.</p>", **kw)
    r.pop("descriptionPlain")
    return r


def test_lever_html_filled_with_null_url_and_no_plain_text_is_removed_and_stays_removed():
    first = run([lever("A"), lever("B")])
    assert {A, B} <= ids(first)
    second = run([filled_html(), lever("B")], first, T2)
    assert A not in ids(second) and B in ids(second)
    assert second["sources"][0]["status"] == "ok"                       # known status, not a malformed record
    third = run(RuntimeError("down"), second, T3)                       # failed refresh cannot restore it
    assert A not in ids(third) and B in ids(third)
    assert A not in ids(run([lever("B"), None], second, T3))            # nor can an incomplete response


@pytest.mark.parametrize("field,value", [
    ("description", "<p>This position has been filled.</p>"),
    ("description", "<div><b>Update:</b> this&nbsp;position has been&nbsp;filled</div>"),
    ("description", "&lt;p&gt;This position has been filled.&lt;/p&gt;"),                    # escaped HTML
    ("additional", "<p>Applications are now closed.</p>"),
    ("additionalPlain", "We are no longer accepting applications."),
    ("descriptionPlain", "This position has been filled."),
    ("lists", [{"text": "Status", "content": "<li>This job is closed.</li>"}]),
])
def test_lever_closure_is_detected_in_every_description_field_html_or_plain(field, value):
    first = run([lever("A")])
    rec = lever("A", hostedUrl=None, applyUrl=None, **{field: value})
    res, _ = PARSERS["lever"]([rec])
    assert res.closed_ids == {"A"} and res.bad == 0, (field, value)
    assert A not in ids(run([rec], first, T2))


def test_lever_html_closure_beats_an_open_duplicate_and_bad_publication_fields():
    first = run([lever("A")])
    for pair in ([filled_html(), lever("A")], [lever("A"), filled_html()]):
        assert A not in ids(run(pair, first, T2)) and A not in ids(run(pair))
    for broken in ({"categories": None}, {"hostedUrl": "javascript:x"}, {"createdAt": "never", "lists": 5}):
        rec = lever("A", description="<p>This position has been filled.</p>", **broken)
        assert A not in ids(run([rec], first, T2))


def test_html_only_lever_description_is_normalised_for_classification_and_summary():
    html = "<p>Freshers welcome.</p><p>We build things &amp; ship them.</p>"
    rec = lever("A", text="Analyst", description=html)
    rec.pop("descriptionPlain")
    out = run([rec])
    j = out["jobs"][0]
    assert j["experience"] == "Entry level (stated in description)" and "<" not in j["summary"] and "&amp;" not in j["summary"]
    assert "ship them" in j["summary"]


def test_an_open_html_description_is_not_treated_as_closed():
    rec = lever("A", description="<p>We are hiring! Applications are open.</p>")
    assert A in ids(run([rec]))


# ---- 2. contract duration vs mandatory experience
@pytest.mark.parametrize("desc", [
    "Minimum 24 months of experience required, and this is a fixed-term contract.",
    "Minimum 24 months of experience required; this is a fixed-term contract.",
    "This is a fixed-term contract. Minimum 24 months of experience required.",
    "Minimum 24 months of experience required but the contract is for 6 months.",
    "Fixed-term contract, minimum 24 months of experience is required.",
    "Minimum 2 years of experience required, and this is a fixed-term contract.",
])
def test_mandatory_experience_overrides_intern_title_even_with_contract_wording(desc):
    assert classify("Data Intern", desc)[0] == "years", desc
    assert classify("Analyst", "Freshers welcome. " + desc)[0] == "years", desc


@pytest.mark.parametrize("title,desc,kind", [
    ("Data Intern", "This is a fixed-term contract of 6 months. No experience required.", "fresher"),
    ("Data Intern", "6 months contractual internship.", "fresher"),
    ("Field Facilitator", "A 6 months contractual role.", "nosignal"),
    ("Field Facilitator", "Contract duration is 24 months. Candidates should have experience.", "nosignal"),
    ("Data Intern", "Fixed-term contract: 24 months. Experience not required.", "fresher"),
])
def test_contract_duration_without_an_experience_requirement_is_still_not_experience(title, desc, kind):
    assert classify(title, desc)[0] == kind, desc

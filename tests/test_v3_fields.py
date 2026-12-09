"""Disclosed-only v3 fields: graduation batches, deadline, salary. Nothing is inferred or invented."""
import pytest
from livefeed.parse import PARSERS, graduation_batches, _salary


@pytest.mark.parametrize("text,want", [
    ("Open to the 2025 batch.", [2025]), ("Class of 2026 and batch of 2025 graduates", [2025, 2026]), ("2024/2025 pass-outs welcome", [2024, 2025]),
    ("Graduating in 2026", [2026]), ("We were founded in 2019. Posted 2025.", []), ("5 years of experience", []), ("", [])])
def test_graduation_batches_only_from_explicit_wording(text, want):
    assert graduation_batches(text) == want


def test_salary_only_when_a_positive_amount_is_stated():
    assert _salary({"min": 300000, "max": 500000, "currency": "inr", "interval": "per-year-salary"}) == "INR 300,000 - 500,000 per year"
    assert _salary({"min": 0, "max": 0, "currency": "INR", "interval": "per-year-salary"}) is None       # the real Lever "not disclosed" shape
    assert _salary({"min": 100, "max": 100, "currency": "USD", "interval": "per-hour-wage"}) == "USD 100 per hour"
    assert _salary({"min": 5, "currency": "rupees"}) is None and _salary(None) is None and _salary("x") is None


def gh(deadline):
    return {"jobs": [{"id": 1, "title": "Graduate Trainee", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1", "location": {"name": "Pune"},
                      "content": "2026 batch. Freshers welcome.", "application_deadline": deadline}]}


def test_future_deadline_published_past_deadline_closes_the_vacancy_missing_stays_absent():
    j = PARSERS["greenhouse"](gh("2099-01-05T02:45:00-05:00"))[0][0]
    assert j["deadline"] == "2099-01-05T07:45:00Z" and j["graduation_batches"] == [2026]
    r = PARSERS["greenhouse"](gh("2020-01-01T00:00:00-05:00"))[0]
    assert list(r) == [] and r.closed == 1
    assert "deadline" not in PARSERS["greenhouse"](gh(None))[0][0]


def test_lever_salary_range_published_only_when_disclosed():
    base = {"id": "a1", "text": "Intern", "hostedUrl": "https://jobs.lever.co/acme/a1", "country": "IN", "categories": {"location": "Pune"},
            "descriptionPlain": "x", "createdAt": 1700000000000}
    assert PARSERS["lever"]([dict(base, salaryRange={"min": 400000, "max": 600000, "currency": "INR", "interval": "per-year-salary"})])[0][0]["salary"] == "INR 400,000 - 600,000 per year"
    assert "salary" not in PARSERS["lever"]([dict(base, salaryRange={"min": 0, "max": 0, "currency": "INR", "interval": "per-year-salary"})])[0][0]

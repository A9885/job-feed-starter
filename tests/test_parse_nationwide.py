"""Stage 2: nationwide location logic inside the Greenhouse/Lever/Ashby parsers."""
import pytest
from livefeed.parse import PARSERS


def gh(loc, offices=(), jid=1):
    return {"jobs": [{"id": jid, "title": "Graduate Trainee", "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{jid}",
                      "location": {"name": loc}, "offices": [{"name": o} for o in offices], "content": "Freshers welcome."}]}


def cities(loc, offices=()):
    jobs, _ = PARSERS["greenhouse"](gh(loc, offices))
    return jobs[0]["cities"] if jobs else None


@pytest.mark.parametrize("loc,want", [("Tirupati, Andhra Pradesh", ["Tirupati"]), ("Patiala, Punjab, India", ["Patiala"]),
                                      ("Haldwani", ["Haldwani"]), ("Prayagraj, India", ["Prayagraj"]), ("Mohali", ["Mohali"]),
                                      ("Visakhapatnam", ["Visakhapatnam"]), ("Vizag", ["Visakhapatnam"])])
def test_tier2_and_tier3_cities_are_kept_with_their_own_name(loc, want):
    assert cities(loc) == want


def test_multiple_locations_across_regions():
    assert cities("Guwahati; Imphal | Shillong") == ["Guwahati", "Imphal", "Shillong"]
    assert cities("Pune", offices=["Indore", "Bhubaneswar"]) == ["Pune", "Indore", "Bhubaneswar"]


@pytest.mark.parametrize("loc", ["Hyderabad, Pakistan", "Salem", "Salem, OR", "Delhi, NY", "Kochi, Japan", "London, UK", "Remote - Worldwide"])
def test_foreign_collisions_and_worldwide_remote_are_not_published(loc):
    assert cities(loc) is None


def test_india_eligible_remote_kept_without_inventing_a_city():
    assert cities("Remote - India") == ["Remote (India)"]
    assert cities("India") == ["India"]


def test_state_only_location_is_india_but_no_city_is_invented():
    assert cities("Maharashtra") == ["India"]


def test_mixed_foreign_and_indian_segments_keep_only_the_indian_city():
    assert cities("London, UK; Pune, India") == ["Pune"]


def test_legacy_city_names_are_stable():
    assert cities("New Delhi") == ["New Delhi"] and cities("Bangalore") == ["Bengaluru"] and cities("Gurgaon") == ["Gurugram"]


def test_lever_and_ashby_use_the_same_nationwide_rule():
    lv = [{"id": "a1", "text": "Intern", "hostedUrl": "https://jobs.lever.co/acme/a1", "country": "IN", "categories": {"location": "Jabalpur"},
           "descriptionPlain": "x", "createdAt": 1700000000000}]
    jobs, _ = PARSERS["lever"](lv)
    assert jobs and jobs[0]["cities"] == ["Jabalpur"]

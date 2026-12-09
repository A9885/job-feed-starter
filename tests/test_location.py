import pytest
from livefeed.location import CITY_STATE, REGIONS, STATES, UTS, resolve, state_of, work_mode


def test_28_states_8_uts_and_every_city_maps_to_a_real_region():
    assert len(STATES) == 28 and len(UTS) == 8 and len(set(REGIONS)) == 36
    assert set(CITY_STATE.values()) <= set(REGIONS)


def test_cities_cover_every_state_and_ut():
    covered = set(CITY_STATE.values())
    assert covered == set(REGIONS), sorted(set(REGIONS) - covered)


@pytest.mark.parametrize("text,city,state", [
    ("Bangalore, India", "Bengaluru", "Karnataka"), ("Gurgaon", "Gurugram", "Haryana"), ("Bombay", "Mumbai", "Maharashtra"),
    ("Trivandrum, Kerala", "Thiruvananthapuram", "Kerala"), ("Vizag", "Visakhapatnam", "Andhra Pradesh"),
    ("Mohali, Punjab", "Mohali", "Punjab"), ("Panchkula", "Panchkula", "Haryana"), ("Guwahati, Assam, India", "Guwahati", "Assam"),
    ("Pondicherry", "Puducherry", "Puducherry"), ("Hosur, Tamil Nadu", "Hosur", "Tamil Nadu"),
])
def test_aliases_resolve_to_canonical_city_and_state(text, city, state):
    r = resolve(text)
    assert city in r["cities"] and state in r["states"] and r["india"] is True


def test_multiple_locations_kept():
    r = resolve("Pune; Hyderabad | Indore")
    assert r["cities"] == ["Pune", "Hyderabad", "Indore"] and r["states"] == ["Maharashtra", "Telangana", "Madhya Pradesh"]


@pytest.mark.parametrize("text", ["Hyderabad, Pakistan", "Salem, United States", "London, UK", "Remote - Germany"])
def test_foreign_places_with_shared_names_are_not_indian(text):
    r = resolve(text)
    assert r["india"] is False and r["cities"] == []


def test_worldwide_remote_is_not_indian_unless_india_named():
    assert resolve("Remote - Worldwide")["india"] is None and resolve("Remote - Worldwide")["remote_india"] is False
    r = resolve("Remote - India")
    assert r["india"] is True and r["remote_india"] is True and r["mode"] == "remote"
    assert resolve("Remote (Worldwide, India eligible)")["remote_india"] is True


def test_unknown_place_is_not_guessed():
    r = resolve("Atlantis")
    assert r["cities"] == [] and r["india"] is None


def test_work_mode_and_hint():
    assert work_mode("Hybrid - Pune") == "hybrid" and work_mode("Pune", hint="Remote") == "remote"
    assert work_mode("On-site, Pune") == "onsite" and work_mode("Pune") is None


def test_state_of():
    assert state_of("Bangalore") == "Karnataka" and state_of("Nowhere") is None

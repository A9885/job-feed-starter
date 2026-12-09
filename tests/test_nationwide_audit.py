"""Phase-2 audit: every state/UT and supported city resolves; region names containing 'and' are never split into a place plus junk."""
import pytest
from livefeed import location as L
from livefeed.parse import PARSERS

CITY_STATES = {"Goa", "Chandigarh", "Delhi", "Puducherry"}      # regions whose capital shares the name: a city hit there is correct


@pytest.mark.parametrize("region", L.REGIONS)
def test_every_state_and_ut_resolves_from_its_name(region):
    r = L.resolve(f"{region}, India")
    assert r["india"] is True and region in r["states"]
    if region not in CITY_STATES:
        assert r["cities"] == []                              # a state name alone never invents a city


def test_there_are_28_states_and_8_uts_and_each_has_a_supported_city():
    assert (len(L.STATES), len(L.UTS), len(L.REGIONS)) == (28, 8, 36)
    assert {L.CITY_STATE[c] for c in L.CITY_STATE} == set(L.REGIONS)


@pytest.mark.parametrize("city", sorted(L.CITY_STATE))
def test_every_supported_city_resolves_to_its_own_state(city):
    r = L.resolve(f"{city}, India")
    assert city in r["cities"] and L.CITY_STATE[city] in r["states"]


@pytest.mark.parametrize("text,state", [("Jammu and Kashmir", "Jammu and Kashmir"), ("Andaman and Nicobar Islands", "Andaman and Nicobar Islands"),
                                        ("Dadra and Nagar Haveli and Daman and Diu", "Dadra and Nagar Haveli and Daman and Diu"),
                                        ("Daman and Diu", "Dadra and Nagar Haveli and Daman and Diu")])
def test_region_names_containing_and_are_one_place_end_to_end(text, state):
    r = L.resolve(text)
    assert r["states"] == [state] and r["cities"] == []
    d = {"jobs": [{"id": 1, "title": "Graduate Trainee", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1", "location": {"name": text},
                   "content": "Freshers welcome."}]}
    job = PARSERS["greenhouse"](d)[0][0]
    assert job["states"] == [state] and job["city"] == "India"   # no invented city


def test_two_real_cities_joined_by_and_are_still_split():
    assert L.resolve("Pune and Mumbai")["cities"] == ["Pune", "Mumbai"]
    assert L.resolve("Srinagar, Jammu and Kashmir")["cities"] == ["Srinagar"]

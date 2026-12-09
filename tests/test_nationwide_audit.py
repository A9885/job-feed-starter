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


def test_state_alone_never_infers_city():
    from livefeed.location import resolve, REGIONS, CITY_STATE
    for r in REGIONS:
        for s in (r, r + ", India"):
            x = resolve(s)
            assert r in x["states"]
            assert x["cities"] in ([], [r]) and (not x["cities"] or r in CITY_STATE)   # only a UT that is itself the city (Delhi, Chandigarh, Puducherry)
    assert resolve("Goa, India")["cities"] == [] and resolve("Goa")["cities"] == []
    x = resolve("Panaji, Goa")
    assert x["cities"] == ["Panaji"] and x["states"] == ["Goa"]
    assert resolve("Karnataka, India")["cities"] == [] and resolve("Jammu and Kashmir")["cities"] == []


def test_state_only_vacancies_end_to_end_have_no_invented_city():
    from datetime import datetime, timezone
    from livefeed.run import build
    from livefeed.location import REGIONS
    def one(loc):
        f = lambda ats, i: [{"id": "1", "text": "Data Intern", "country": "IN", "categories": {"location": loc}, "createdAt": 1790000000000,
                              "hostedUrl": "https://jobs.lever.co/acme/1", "descriptionPlain": ""}] if ats == "lever" else {"jobs": []}
        o = build([{"name": "Acme", "ats": "lever", "id": "acme"}], {"jobs": [], "sources": [], "last_verified": None},
                  datetime(2026, 12, 9, tzinfo=timezone.utc), f)
        return o["jobs"][0]
    for r in REGIONS:
        for loc in (r, r + ", India"):
            j = one(loc)
            assert r in j["states"], loc
            assert j["cities"] in (["India"], [r], ["New Delhi"]), (loc, j["cities"])   # a UT that is itself the city (Delhi, Chandigarh, Puducherry)
    assert one("Goa, India")["cities"] == ["India"] and one("Panaji, Goa")["cities"] == ["Panaji"]
    assert one("Goa; Pune")["cities"] == ["Pune"]

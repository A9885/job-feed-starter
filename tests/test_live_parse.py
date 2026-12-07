import json, os
import pytest
from livefeed.fetch import build_url, fetch_all
from livefeed.parse import PARSERS, is_india, city_of, html_to_text

FX = os.path.join(os.path.dirname(__file__), "fixtures", "live")


def fx(name):
    with open(os.path.join(FX, name)) as f:
        return json.load(f)


def test_greenhouse_real_fixture_keeps_india_drops_us():
    jobs, name = PARSERS["greenhouse"](fx("greenhouse.json"))
    assert name in ("Groww", "Stripe")
    titles = {j["title"] for j in jobs}
    assert "Content - Intern" in titles
    # the fixture's stripe.com apply URL is not an allow-listed host -> skipped (counted); San Francisco job dropped
    assert len(jobs) == 2 and jobs.skipped == 1 and jobs.listed == 4
    j = next(j for j in jobs if j["title"] == "Content - Intern")
    assert j["city"] == "Bengaluru" and j["apply_url"].startswith("https://")
    assert j["posted_at"].endswith("Z") and "<" not in j["desc"] and "&lt;" not in j["desc"]


def test_lever_real_fixture_uses_country_in():
    jobs, _ = PARSERS["lever"](fx("lever.json"))
    titles = {j["title"] for j in jobs}
    assert "Intern - Talent Acquisition" in titles
    assert "Cloud & IT Operations Engineer" not in titles  # country LU
    j = next(j for j in jobs if j["title"].startswith("Intern"))
    assert j["posted_at"].endswith("Z") and j["apply_url"].startswith("https://jobs.lever.co/")


def test_ashby_real_fixture():
    jobs, _ = PARSERS["ashby"](fx("ashby.json"))
    assert {j["city"] for j in jobs} == {"New Delhi", "Bengaluru"}  # SF job dropped
    assert all(j["posted_at"].endswith("Z") for j in jobs)


def test_ashby_unlisted_skipped_and_secondary_location():
    # SYNTHETIC: derived from a real shape, fields edited
    base = fx("ashby.json")["jobs"][2]  # real San Francisco job
    unlisted = dict(base, id="u1", isListed=False, location="Pune, India")
    secondary = dict(base, id="s1", secondaryLocations=[{"location": "Mumbai, India"}])
    jobs, _ = PARSERS["ashby"]({"jobs": [unlisted, secondary]})
    assert [j["native_id"] for j in jobs] == ["s1"] and jobs[0]["city"] == "Mumbai"


def test_http_apply_url_dropped():
    # SYNTHETIC
    j = {"id": 1, "title": "Intern", "absolute_url": "http://x.example/1", "location": {"name": "Pune"}}
    assert PARSERS["greenhouse"]({"jobs": [j]})[0] == []


def test_bad_shape_raises():
    with pytest.raises(ValueError):
        PARSERS["greenhouse"]({"oops": 1})
    with pytest.raises(ValueError):
        PARSERS["lever"]({"oops": 1})


@pytest.mark.parametrize("text,expected", [
    ("Bengaluru, India", True), ("Remote - India", True), ("Gurgaon", True), ("New Delhi", True),
    ("Indianapolis, IN", False), ("Indiana, USA", False), ("Remote - US", False), ("San Francisco, CA", False),
    ("", False),
])
def test_is_india(text, expected):  # SYNTHETIC strings
    assert is_india(text) is expected


def test_city_of():
    assert city_of("Bangalore, Karnataka") == "Bengaluru"
    assert city_of("Remote, India") == "Remote (India)"
    assert city_of("India") == "India"


def test_html_to_text_unescapes_greenhouse_content():
    assert html_to_text("&lt;p&gt;Hi &amp;amp; bye&lt;/p&gt;") == "Hi & bye"


def test_url_allowlist_and_id_validation():
    assert build_url("lever", "paytm").startswith("https://api.lever.co/")
    for ats, i in [("evil", "x"), ("lever", "../x"), ("lever", "a/b"), ("lever", "a?b=1"), ("lever", ""), ("lever", None)]:
        with pytest.raises(ValueError):
            build_url(ats, i)


def test_fetch_all_captures_errors():
    def f(ats, i):
        if i == "bad":
            raise RuntimeError("HTTP 500")
        return {"ok": 1}
    r = fetch_all([{"ats": "lever", "id": "a"}, {"ats": "lever", "id": "bad"}], f)
    assert r[0] == ({"ok": 1}, None) and "HTTP 500" in r[1][1]

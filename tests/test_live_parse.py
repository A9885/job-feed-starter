import json, os, re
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


# ---- summary / details (optional fields) ----
from livefeed.parse import to_paragraphs, _clip, SUMMARY_MAX, DETAILS_MAX


@pytest.mark.parametrize("name", ["greenhouse", "lever", "ashby"])
def test_real_fixtures_give_clean_summary_and_details(name):
    jobs, _ = PARSERS[name](fx(name + ".json"))
    assert jobs
    for j in jobs:
        assert 0 < len(j["summary"]) <= SUMMARY_MAX and len(j["details"]) <= DETAILS_MAX
        assert len(j["details"]) > len(j["summary"])
        for k in ("summary", "details"):
            assert not re.search(r"</?[a-zA-Z][^>]*>|&[a-z]+;|&lt;", j[k]), j[k][:200]
        assert j["summary"].rstrip("…").split()[0] in j["details"]


def test_greenhouse_paragraphs_preserved():
    jobs, _ = PARSERS["greenhouse"](fx("greenhouse.json"))
    assert any("\n\n" in j["details"] for j in jobs)


def test_html_entities_script_style_stripped():
    # SYNTHETIC
    raw = "&lt;style&gt;p{color:red}&lt;/style&gt;&lt;p&gt;Fish &amp;amp; Chips&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;&lt;p&gt;Second&lt;/p&gt;"
    assert to_paragraphs(raw) == "Fish & Chips\n\nSecond"
    assert to_paragraphs("<script>x") == ""  # unterminated script dropped
    assert "<" not in to_paragraphs("&amp;lt;b&amp;gt;hi&amp;lt;/b&amp;gt;")


def test_missing_or_empty_description_omits_fields():
    # SYNTHETIC
    j = {"id": 1, "title": "Intern", "absolute_url": "https://boards.greenhouse.io/x/1", "location": {"name": "Pune"}}
    for content in (None, "", "&lt;p&gt;&lt;/p&gt;"):
        p = PARSERS["greenhouse"]({"jobs": [dict(j, content=content)]})[0][0]
        assert "summary" not in p and "details" not in p


def test_clip_word_boundary_and_long_text():
    # SYNTHETIC
    t = "word " * 1000
    c = _clip(t.strip(), 220)
    assert len(c) <= 220 and c.endswith("…") and c[:-1].split()[-1] == "word"
    assert _clip("short", 220) == "short"
    assert len(_clip("x" * 5000, 220)) == 220  # no spaces: hard cut


def test_unicode_preserved():
    # SYNTHETIC
    assert to_paragraphs("<p>नमस्ते café – 日本</p>") == "नमस्ते café – 日本"

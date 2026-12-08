"""Tiny job feed for freshers. Read data/jobs.json, clean it, and filter it."""
import json, re

CITY_ALIASES = {"bangalore": "Bengaluru", "gurgaon": "Gurugram", "delhi": "New Delhi", "navi mumbai": "Mumbai",
                "mysore": "Mysuru", "mangalore": "Mangaluru", "trivandrum": "Thiruvananthapuram"}

def load(path="data/jobs.json"):
    with open(path) as f:
        return json.load(f)

def normalize_city(city):
    c = city.strip().lower()
    return CITY_ALIASES.get(c, c.title())

_YEAR_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:(?:-|\u2013|to)\s*(\d+(?:\.\d+)?))?\s*\+?\s*(years?|yrs?|months?|mos?)\b")
_GRAD_YEAR = re.compile(r"\b(?:19|20)\d\d\b")

def min_years(experience):
    """Smallest number of years a post accepts. 'Fresher'/'Internship' = 0.
    Only a number with a year/month unit counts ('0-2 yrs', '6 months' -> 0, '18 months' -> 1). A bare 4-digit year
    ('2025 batch', 'graduating 2024') is a graduation year, never experience: 0 if it says batch/graduate/pass-out,
    else unknown. Other unrelated numbers ('10 LPA', 'Level 3') are ignored; a field that is only '2' / '1-3' / '5+' is still read as years."""
    e = experience.lower()
    if re.search(r"\b(?:freshers?|intern(?:ship)?s?)\b", e):  # word match: "Internal transfer", "refresher" are not freshers
        return 0
    m = _YEAR_UNIT.search(e)
    if m:
        n = float(m.group(1))
        return int(n // 12) if m.group(3).startswith("m") else int(n)
    if _GRAD_YEAR.search(e):
        return 0 if re.search(r"batch|graduat|pass[- ]?out|class of", e) else None
    bare = re.fullmatch(r"\s*(\d{1,2})(?:\s*(?:-|\u2013|to)\s*\d{1,2})?\s*\+?\s*", e)  # whole field is just '2' / '1-3' / '5+'
    return int(bare.group(1)) if bare else None

def is_fresher(job):
    """A post is for freshers if it accepts 0 or 1 years."""
    y = min_years(job["experience"])
    return y is not None and y <= 1

def dedupe(jobs):
    """Remove the same post listed twice (same company + title + city)."""
    seen, out = set(), []
    for j in jobs:
        k = (j["company"].strip().lower(), j["title"].strip().lower(), normalize_city(j["city"]))
        if k not in seen:
            seen.add(k)
            out.append(j)
    return out

def fresher_feed(jobs):
    # Filter BEFORE dedupe: a non-fresher post listed first must not shadow a fresher twin (QA fix).
    return [dict(j, city=normalize_city(j["city"])) for j in dedupe([j for j in jobs if is_fresher(j)])]

def search(jobs, city=None, role_contains=None, fresher_only=True):
    """Cleaned jobs, newest first. city is alias/case-insensitive; role_contains matches the title."""
    pool = [j for j in jobs if is_fresher(j)] if fresher_only else jobs  # filter before dedupe (see fresher_feed)
    out = [dict(j, city=normalize_city(j["city"])) for j in dedupe(pool)]
    if city:
        c = normalize_city(city)
        out = [j for j in out if j["city"] == c]
    if role_contains:
        q = role_contains.strip().lower()
        out = [j for j in out if q in j["title"].lower()]
    return sorted(out, key=lambda j: j["posted_on"], reverse=True)

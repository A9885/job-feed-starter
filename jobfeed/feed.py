"""Tiny job feed for freshers. Read data/jobs.json, clean it, and filter it."""
import json, re

CITY_ALIASES = {"bangalore": "Bengaluru", "gurgaon": "Gurugram", "delhi": "New Delhi", "navi mumbai": "Mumbai"}

def load(path="data/jobs.json"):
    with open(path) as f:
        return json.load(f)

def normalize_city(city):
    c = city.strip().lower()
    return CITY_ALIASES.get(c, c.title())

def min_years(experience):
    """Smallest number of years a post accepts. 'Fresher'/'Internship' = 0."""
    e = experience.lower()
    if "fresher" in e or "intern" in e:
        return 0
    nums = re.findall(r"\d+", e)
    return int(nums[0]) if nums else None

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

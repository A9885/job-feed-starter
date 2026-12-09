"""Build docs/programmes.json: official graduate / early-careers pages that cannot be integrated as vacancy feeds.
Usage: python scripts/verify_programmes.py [--seed livefeed/programmes_seed.json] [--out docs/programmes.json]
An entry is published only if the employer's own https page answers 200 on the SAME registrable site AND the page text actually mentions
at least one early-careers term. `categories` are exactly the terms found on the page (evidence, not a claim of open roles); `geography`
is 'India' only when the URL itself is India-specific. Programmes are NEVER counted as vacancies. One GET per page, no JS, no auth."""
import argparse, json, re, sys, time, urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

UA = "fresher-job-feed/1.0 (+https://github.com/A9885/job-feed-starter)"
TERMS = {"graduate": r"\bgraduate (?:programme|program|trainee|hiring|engineer|scheme|opportunit)\w*", "trainee": r"\btrainee\w*",
         "internship": r"\binternship\w*", "campus": r"\bcampus (?:hiring|recruit\w*|programme|program)", "early careers": r"\bearly careers?\b",
         "apprenticeship": r"\bapprentice\w*", "freshers": r"\bfreshers?\b", "students": r"\bstudents? (?:programme|program|and graduates|&amp; graduates)"}
INDIA_URL = re.compile(r"/in(?:/|-|$)|/india|\.in/|in-en|en_in|careers\.[a-z]+\.in|\.co\.in", re.I)


def site(host):
    return ".".join((host or "").lower().split(".")[-2:])


def check(entry, get=None):
    u = urlsplit(entry["url"])
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
        return None
    try:
        if get:
            status, final, text = get(entry["url"])
        else:
            r = urllib.request.urlopen(urllib.request.Request(entry["url"], headers={"User-Agent": UA}), timeout=20)
            status, final, text = r.status, r.geturl(), r.read(600_000).decode("utf-8", "ignore")
    except Exception:
        return None
    f = urlsplit(final)
    if status != 200 or f.scheme != "https" or site(f.hostname) != site(u.hostname):
        return None
    found = [k for k, rx in TERMS.items() if re.search(rx, text, re.I)]
    if not found:
        return None
    return {"company": entry["company"], "programme": "Early-careers and graduate hiring (as described on the official page)", "careers_url": entry["url"],
            "categories": found, "geography": "India" if INDIA_URL.search(entry["url"]) else "Not disclosed (global careers page)"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", default="livefeed/programmes_seed.json")
    ap.add_argument("--out", default="docs/programmes.json")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for e in json.load(open(a.seed)):
        r = check(e)
        print(("OK   " if r else "SKIP ") + e["company"], r["categories"] if r else "")
        if r:
            out.append({**r, "last_verified": now})
        time.sleep(0.5)
    json.dump({"schema": 1, "generated_at": now, "note": "Career programmes, NOT vacancies: never counted in the vacancy totals.", "programmes": out},
              open(a.out, "w"), indent=1)
    print(f"{len(out)} programmes written to {a.out}")


if __name__ == "__main__":
    main()

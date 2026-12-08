"""Discover ATS board ids from employers' OWN public career pages (no slug guessing).
Usage: python scripts/discover_boards.py domains.txt [--out candidates.json]
For each domain it fetches the home/careers page (one GET each, robots-polite UA, no auth, no JS, no CAPTCHA handling) and extracts links to the
supported ATS hosts. Output is a CANDIDATE list only: run scripts/verify_boards.py before anything is added to companies.json."""
import argparse, json, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "fresher-job-feed/1.0 (+https://github.com/A9885/job-feed-starter)"
PATTERNS = {
    "greenhouse": re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)", re.I),
    "lever": re.compile(r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_-]+)", re.I),
    "ashby": re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)", re.I),
    "smartrecruiters": re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)", re.I),
}
SKIP = {"embed", "jobs", "api", "v1", "boards", "static", "assets", "my-applications", "jobs-api"}
PATHS = ("/careers", "/careers/", "/jobs", "/about/careers", "")


def get(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(2_000_000).decode("utf-8", "replace")


def find(html):
    out = set()
    for ats, rx in PATTERNS.items():
        for m in rx.finditer(html):
            if m.group(1).lower() not in SKIP:
                out.add((ats, m.group(1)))
    return out


def discover(domain):
    found, err = set(), None
    for host in (f"careers.{domain}", domain):
        for path in PATHS:
            try:
                found |= find(get(f"https://{host}{path}"))
            except Exception as e:  # unreachable / blocked / 404: just try the next URL
                err = f"{type(e).__name__}"
            if found:
                return domain, sorted(found), None
    return domain, [], err


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("domains")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    doms = [d.strip() for d in open(a.domains) if d.strip() and not d.startswith("#")]
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(discover, doms))
    cands = [{"name": d, "ats": ats, "id": i, "source_domain": d} for d, f, _ in res for ats, i in f]
    for d, f, e in res:
        print(f"{d:28} {', '.join(f'{a}:{i}' for a, i in f) or '-'} {e or ''}")
    print(f"{sum(bool(f) for _, f, _ in res)} of {len(res)} domains exposed a supported ATS link", file=sys.stderr)
    if a.out:
        json.dump(cands, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()

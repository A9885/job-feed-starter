"""Validate a live_jobs.json snapshot (schema 2). Exit 1 with one message per problem.
Usage: python scripts/validate_snapshot.py FILE [--max-age-hours N] [--min-sources-ok N]"""
import argparse, hashlib, json, os, re, sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from livefeed.hosts import TRUSTED_HOSTS

try:
    from livefeed.dedupe import canonical_url
except ImportError:  # fallback until livefeed/dedupe.py exists
    def canonical_url(u):
        p = urlsplit(u)
        return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))

TOP = ("schema", "generated_at", "last_verified", "sources", "totals", "stats", "jobs")
JOB = ("id", "company", "title", "city", "cities", "country", "location", "source",
       "experience", "experience_ambiguous", "apply_url", "first_seen", "last_verified")


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def check(d, max_age_hours=None, min_sources_ok=None, now=None):
    now = now or datetime.now(timezone.utc)
    e = []
    if not isinstance(d, dict):
        return ["top level is not an object"]
    if d.get("schema") != 2:
        return [f"schema is {d.get('schema')!r}, expected 2"]
    e += [f"missing top-level key {k!r}" for k in TOP if k not in d]
    if e:
        return e
    try:
        gen = ts(d["generated_at"])
        if max_age_hours is not None and now - gen > timedelta(hours=max_age_hours):
            e.append(f"stale: generated_at {d['generated_at']} is older than {max_age_hours}h")
        if gen - now > timedelta(minutes=5):
            e.append("generated_at is in the future")
    except Exception:
        e.append(f"generated_at not parseable: {d['generated_at']!r}")
    jobs, srcs, t = d["jobs"], d["sources"], d["totals"]
    ok = sum(1 for s in srcs if s.get("status") == "ok")
    if min_sources_ok is not None and ok < min_sources_ok:
        e.append(f"only {ok} sources ok, need >= {min_sources_ok}")
    ids, urls = set(), set()
    for i, j in enumerate(jobs):
        w = f"jobs[{i}] ({j.get('id')})"
        miss = [k for k in JOB if k not in j]
        if miss:
            e.append(f"{w}: missing {miss}")
            continue
        c = j["cities"]
        if not (isinstance(c, list) and c and c[0] == j["city"]):
            e.append(f"{w}: cities must be a non-empty list with cities[0]==city")
        for k, cap in (("summary", 221), ("details", 1501)):  # optional, additive to schema 2
            v = j.get(k)
            if v is None:
                continue
            if not isinstance(v, str):
                e.append(f"{w}: {k} must be a string")
            elif len(v) > cap:
                e.append(f"{w}: {k} longer than {cap - 1} chars")
            elif "<" in v and ">" in v and re.search(r"</?[a-zA-Z][^>]*>", v):
                e.append(f"{w}: {k} contains HTML")
        u = urlsplit(j["apply_url"])
        if u.scheme != "https":
            e.append(f"{w}: apply_url is not https")
        elif u.hostname not in TRUSTED_HOSTS:
            e.append(f"{w}: apply_url host {u.hostname!r} not in TRUSTED_HOSTS")
        if j["id"] in ids:
            e.append(f"{w}: duplicate id")
        ids.add(j["id"])
        cu = canonical_url(j["apply_url"])
        if cu in urls:
            e.append(f"{w}: duplicate canonical apply_url {cu}")
        urls.add(cu)
        try:
            if ts(j["last_verified"]) - now > timedelta(minutes=5):
                e.append(f"{w}: last_verified in the future")
        except Exception:
            e.append(f"{w}: last_verified not parseable")
    amb = sum(1 for j in jobs if j.get("experience_ambiguous"))
    by = {}
    for j in jobs:
        by[j.get("source")] = by.get(j.get("source"), 0) + 1
    want = {"jobs": len(jobs), "ambiguous": amb, "fresher": len(jobs) - amb,
            "sources_ok": ok, "sources_failed": len(srcs) - ok}
    for k, v in want.items():
        if t.get(k) != v:
            e.append(f"totals.{k}={t.get(k)!r} but data says {v}")
    for k, v in (t.get("by_source") or {}).items():
        if by.get(k, 0) != v:
            e.append(f"totals.by_source.{k}={v} but data says {by.get(k, 0)}")
    return e


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--max-age-hours", type=float)
    ap.add_argument("--min-sources-ok", type=int)
    a = ap.parse_args(argv)
    raw = open(a.file, "rb").read()
    try:
        d = json.loads(raw)
    except ValueError as ex:
        print(f"INVALID JSON: {ex}", file=sys.stderr)
        return 1
    errs = check(d, a.max_age_hours, a.min_sources_ok)
    for m in errs:
        print("FAIL:", m, file=sys.stderr)
    print("sha256", hashlib.sha256(raw).hexdigest())
    print("generated_at", d.get("generated_at") if isinstance(d, dict) else None)
    if not errs:
        print(f"OK: {len(d['jobs'])} jobs")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())

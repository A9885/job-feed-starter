"""Validate a live_jobs.json snapshot (schema 2). Exit 1 with one message per problem.
Usage: python scripts/validate_snapshot.py FILE [--max-age-hours N] [--min-sources-ok N]"""
import argparse, hashlib, json, os, re, sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from livefeed.classify import KINDS as QUAL_KINDS
from livefeed.hosts import TRUSTED_HOSTS
from livefeed.location import REGIONS as STATE_NAMES
from livefeed.provenance import apply_url_ok, id_parts

try:
    from livefeed.dedupe import canonical_url
except ImportError:  # fallback until livefeed/dedupe.py exists
    def canonical_url(u):
        p = urlsplit(u)
        return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))

POLICY = "strict-2"      # versioned publication policy: confirmed fresher-only (livefeed.run.POLICY mirrors this)
STALE_DAYS = 7          # a vacancy not re-verified this long is no longer eligible for publication (frontend mirrors)
TOP = ("schema", "generated_at", "last_verified", "sources", "totals", "stats", "jobs")
JOB = ("id", "company", "title", "city", "cities", "country", "location", "source",
       "experience", "experience_ambiguous", "apply_url", "first_seen", "last_verified")


ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
LEGACY_SOURCES = ("greenhouse", "lever", "ashby")
SOURCES = LEGACY_SOURCES + ("smartrecruiters",)
STATUSES = ("ok", "failed", "incomplete")
WORK_MODES = ("remote", "hybrid", "onsite", "unknown")
REGIONS = frozenset(STATE_NAMES)


def iso_ok(v, nullable=False):
    """Strict UTC 'Z' timestamp that really parses (frontend mirrors this rule)."""
    if v is None:
        return nullable
    try:
        return isinstance(v, str) and bool(ISO.fullmatch(v)) and ts(v) is not None
    except ValueError:
        return False


def nstr(v, cap=None):
    return isinstance(v, str) and bool(v.strip()) and (cap is None or len(v) <= cap)


def nonnegative_integer(v):
    return type(v) is int and v >= 0 or type(v) is float and v >= 0 and v.is_integer()


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def check(d, max_age_hours=None, min_sources_ok=None, now=None):
    now = now or datetime.now(timezone.utc)
    e = []
    if not isinstance(d, dict):
        return ["top level is not an object"]
    if d.get("schema") != 2:
        return [f"schema is {d.get('schema')!r}, expected 2"]
    if d.get("policy") != POLICY:
        return [f"legacy snapshot: publication policy {d.get('policy')!r} is not {POLICY!r} (regenerate it with the strict classifier)"]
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
    for k in ("generated_at", "last_verified"):
        if not iso_ok(d[k]):
            e.append(f"{k} not a UTC 'Z' timestamp: {d[k]!r}")
    if not (isinstance(jobs, list) and isinstance(srcs, list) and isinstance(t, dict) and isinstance(d["stats"], dict)):
        return e + ["jobs/sources must be lists and totals/stats objects"]
    seen_src = set()
    for i, sc in enumerate(srcs):
        w = f"sources[{i}]"
        if not isinstance(sc, dict):
            e.append(f"{w}: not an object")
            continue
        if sc.get("status") not in STATUSES:
            e.append(f"{w}: status {sc.get('status')!r} not in {STATUSES}")
        if sc.get("ats") not in SOURCES or not nstr(sc.get("id")) or not nstr(sc.get("company")):
            e.append(f"{w}: ats/id/company invalid")
            continue
        key = (sc.get("ats"), sc.get("id"))
        if key in seen_src:
            e.append(f"{w}: duplicate source identity {key[0]}:{key[1]}")
        seen_src.add(key)
        if "count" not in sc:
            e.append(f"{w}: count is required")
        for k in ("count", "listed", "skipped", "empty_streak"):
            v = sc.get(k, 0)
            if not nonnegative_integer(v):
                e.append(f"{w}: {k} must be a non-negative integer")
        if sc.get("error") is not None and not isinstance(sc["error"], str):
            e.append(f"{w}: error must be null or a string")
        if not iso_ok(sc.get("last_ok"), nullable=True):
            e.append(f"{w}: last_ok not a UTC timestamp")
    ok = sum(1 for sc in srcs if isinstance(sc, dict) and sc.get("status") == "ok")
    if min_sources_ok is not None and ok < min_sources_ok:
        e.append(f"only {ok} sources ok, need >= {min_sources_ok}")
    ids, urls = set(), set()
    for i, j in enumerate(jobs):
        if not isinstance(j, dict):
            e.append(f"jobs[{i}]: not an object")
            continue
        w = f"jobs[{i}] ({j.get('id')})"
        miss = [k for k in JOB if k not in j]
        if miss:
            e.append(f"{w}: missing {miss}")
            continue
        for k in ("id", "company", "title", "city", "location", "source", "experience", "apply_url"):
            if not nstr(j[k]):
                e.append(f"{w}: {k} must be a non-empty string")
        if j["country"] != "IN":
            e.append(f"{w}: country must be 'IN', got {j['country']!r}")
        if not isinstance(j["experience_ambiguous"], bool):
            e.append(f"{w}: experience_ambiguous must be a boolean")
        elif j["experience_ambiguous"]:
            e.append(f"{w}: unconfirmed eligibility is never published (experience_ambiguous must be false)")
        # v3 additive optional fields (absent = not disclosed; null is NOT allowed): states, work_mode, employment_type, category
        if "states" in j:
            st = j["states"]
            if not (isinstance(st, list) and st and len(set(st)) == len(st) and all(x in REGIONS for x in st)):
                e.append(f"{w}: states must be a non-empty list of unique Indian state/UT names")
        if "work_mode" in j and j["work_mode"] not in WORK_MODES:
            e.append(f"{w}: work_mode must be one of {WORK_MODES}")
        if "graduation_batches" in j:
            gb = j["graduation_batches"]
            if not (isinstance(gb, list) and gb and gb == sorted(set(gb)) and all(isinstance(y, int) and not isinstance(y, bool) and 2000 <= y <= 2100 for y in gb)):
                e.append(f"{w}: graduation_batches must be a sorted list of unique years 2000-2100")
        if "deadline" in j and not iso_ok(j["deadline"]):
            e.append(f"{w}: deadline must be a UTC timestamp")
        if "salary" in j and (not nstr(j["salary"], 80) or re.search(r"</?[a-zA-Z][^>]*>", j["salary"])):
            e.append(f"{w}: salary must be a non-empty plain string of <= 80 chars")
        for k, cap in (("employment_type", 40), ("category", 60)):
            if k in j and (not nstr(j[k], cap) or re.search(r"</?[a-zA-Z][^>]*>", j[k])):
                e.append(f"{w}: {k} must be a non-empty plain string of <= {cap} chars")
        for k in ("stale", "details_truncated"):  # optional booleans
            if k in j and not isinstance(j[k], bool):
                e.append(f"{w}: {k} must be a boolean")
        if "qualifications" in j:
            q = j["qualifications"]
            if not (isinstance(q, list) and 1 <= len(q) <= len(QUAL_KINDS)
                    and all(isinstance(x, dict) and set(x) == {"kind", "text"} and x["kind"] in QUAL_KINDS and nstr(x["text"], 80)
                            and not re.search(r"</?[a-zA-Z][^>]*>", x["text"]) for x in q)
                    and len({x["kind"] for x in q}) == len(q)):
                e.append(f"{w}: qualifications must be 1-4 unique-kind {{kind, text}} entries (kind in {', '.join(QUAL_KINDS)}; text <= 80 chars, plain)")
        if "qualification" in j and not nstr(j["qualification"], 120):
            e.append(f"{w}: qualification must be a non-empty string of <= 120 chars")
        for k in ("first_seen", "last_verified"):
            if not iso_ok(j[k]):
                e.append(f"{w}: {k} not a UTC timestamp")
        if not iso_ok(j.get("posted_at"), nullable=True):
            e.append(f"{w}: posted_at must be null or a UTC timestamp")
        if j["source"] not in SOURCES:
            e.append(f"{w}: source {j['source']!r} not in {SOURCES}")
        c = j["cities"]
        if not (isinstance(c, list) and c and all(nstr(x) for x in c) and len(set(c)) == len(c) and c[0] == j["city"]):
            e.append(f"{w}: cities must be a non-empty list of unique non-empty strings with cities[0]==city")
        for k, cap in (("summary", 220), ("details", 1500)):  # optional, additive to schema 2 (null is NOT allowed)
            if k not in j:
                continue
            v = j[k]
            if not isinstance(v, str):
                e.append(f"{w}: {k} must be a string")
            elif len(v) > cap:
                e.append(f"{w}: {k} longer than {cap} chars")
            elif "<" in v and ">" in v and re.search(r"</?[a-zA-Z][^>]*>", v):
                e.append(f"{w}: {k} contains HTML")
        if not isinstance(j["apply_url"], str):
            continue
        u = urlsplit(j["apply_url"])
        if u.scheme != "https":
            e.append(f"{w}: apply_url is not https")
        elif u.hostname not in TRUSTED_HOSTS:
            e.append(f"{w}: apply_url host {u.hostname!r} not in TRUSTED_HOSTS")
        parts = id_parts(j["id"])
        if not parts or parts[0] != j["source"]:
            e.append(f"{w}: id must be '<source>:<board>:<requisition>'")
        elif not re.fullmatch(r"[A-Za-z0-9_-]+", parts[1]):
            e.append(f"{w}: board id in id is invalid")
        elif not apply_url_ok(parts[0], parts[1], parts[2], j["apply_url"]):
            e.append(f"{w}: apply_url does not belong to board {parts[1]!r} / requisition {parts[2]!r}")
        if j["id"] in ids:
            e.append(f"{w}: duplicate id")
        ids.add(j["id"])
        cu = canonical_url(j["apply_url"])
        if cu in urls:
            e.append(f"{w}: duplicate canonical apply_url {cu}")
        urls.add(cu)
        for k in ("first_seen", "last_verified"):
            if iso_ok(j[k]) and ts(j[k]) - now > timedelta(minutes=5):
                e.append(f"{w}: {k} in the future")
        if iso_ok(j["last_verified"]) and now - ts(j["last_verified"]) > timedelta(days=STALE_DAYS):
            e.append(f"{w}: last_verified older than {STALE_DAYS} days (expired vacancy must not be published)")
    amb = sum(1 for j in jobs if isinstance(j, dict) and j.get("experience_ambiguous"))
    by = {}
    for j in jobs:
        if isinstance(j, dict) and j.get("source") in SOURCES:
            by[j["source"]] = by.get(j["source"], 0) + 1
    want = {"jobs": len(jobs), "ambiguous": amb, "fresher": len(jobs) - amb,
            "sources_ok": ok, "sources_failed": len(srcs) - ok}
    for k, v in want.items():
        if not nonnegative_integer(t.get(k)) or t[k] != v:
            e.append(f"totals.{k}={t.get(k)!r} but data says {v}")
    bs = t.get("by_source")
    if not isinstance(bs, dict):
        e.append("totals.by_source is required (an object with greenhouse/lever/ashby counts)")
    else:
        used = {sc.get("ats") for sc in srcs if isinstance(sc, dict)}
        for k in SOURCES:  # contract: the three original keys always (zeros included); later providers only when a source uses them
            if k not in LEGACY_SOURCES and k not in used and k not in bs:
                continue
            if not nonnegative_integer(bs.get(k)) or bs[k] != by.get(k, 0):
                e.append(f"totals.by_source.{k}={bs.get(k)!r} but data says {by.get(k, 0)}")
        e += [f"totals.by_source.{k} is not a known source" for k in bs if k not in SOURCES]
    # source.count = published jobs whose id starts with '<ats>:<board>:' (the documented semantics); sources and records agree
    per = {}
    for j in jobs:
        p = id_parts(j.get("id")) if isinstance(j, dict) else None
        if p:
            per[(p[0], p[1])] = per.get((p[0], p[1]), 0) + 1
    for i, sc in enumerate(srcs):
        if not (isinstance(sc, dict) and sc.get("ats") in SOURCES and nstr(sc.get("id")) and nonnegative_integer(sc.get("count"))):
            continue
        want_c = per.get((sc["ats"], sc["id"]), 0)
        if sc["count"] != want_c:
            e.append(f"sources[{i}]: count={sc['count']} but {want_c} published jobs belong to {sc['ats']}:{sc['id']}")
    orphans = sum(n for k, n in per.items() if k not in seen_src)
    if orphans:
        e.append(f"{orphans} published jobs belong to no listed source")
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

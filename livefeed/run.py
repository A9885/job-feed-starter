"""Fetch all companies, classify, merge with the previous file, write atomically."""
import argparse, json, os, sys, tempfile
from datetime import datetime, timezone
from livefeed.classify import classify
from livefeed.dedupe import dedupe_live
from livefeed.fetch import build_url, fetch_all, fetch_json
from livefeed.parse import PARSERS

FMT = "%Y-%m-%dT%H:%M:%SZ"
SCHEMA = 2
SUSPICIOUS_EMPTY_MIN = 5  # a board that listed >= this many jobs last time and now returns [] is not trusted (kept, flagged)
EXCLUSION_STAT = {"senior": "excluded_senior_title", "years": "excluded_years", "closed": "excluded_closed",
                  "negated": "excluded_not_fresher"}


def load_previous(path):
    try:
        with open(path) as f:
            d = json.load(f)
        if d.get("schema") in (1, 2) and isinstance(d.get("jobs"), list) and isinstance(d.get("sources"), list):
            keys = ("id", "company", "title", "city", "source", "apply_url")
            d["jobs"] = [dict(j, cities=j.get("cities") or [j["city"]], country="IN") for j in d["jobs"]
                         if isinstance(j, dict) and all(isinstance(j.get(k), str) for k in keys)]
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {"jobs": [], "sources": [], "last_verified": None}


def write_atomic(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=1, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def build(companies, previous, now, fetch=fetch_json):
    """-> output dict, or None if every source failed."""
    ts = now.strftime(FMT)
    for c in companies:
        build_url(c["ats"], c["id"])  # validates ats + id, raises on bad entries
    prev_jobs = {j.get("id"): j for j in previous["jobs"] if isinstance(j, dict)}
    prev_src = {(s.get("ats"), s.get("id")): s for s in previous["sources"] if isinstance(s, dict)}
    results = fetch_all(companies, fetch)
    jobs, sources = [], []
    stats = {"india_jobs": 0, "excluded_senior_title": 0, "excluded_years": 0, "excluded_no_signal": 0,
             "excluded_closed": 0, "excluded_not_fresher": 0, "skipped_malformed": 0, "duplicates_merged": 0}
    for c, (data, err) in zip(companies, results):
        prefix = f"{c['ats']}:{c['id']}:"
        name, new, listed, skipped = c["name"], [], 0, 0
        old_src = prev_src.get((c["ats"], c["id"]), {})
        if err is None:
            try:
                parsed, api_name = PARSERS[c["ats"]](data)
                name = api_name or name
                listed, skipped = parsed.listed, parsed.skipped
                if listed == 0 and old_src.get("listed", 0) >= SUSPICIOUS_EMPTY_MIN:
                    raise ValueError(f"suspicious empty response (previously {old_src['listed']} listed); keeping previous jobs")
            except Exception as e:
                err = f"bad response: {e}"[:200]
        if err is None:
            stats["skipped_malformed"] += skipped
            stats["excluded_closed"] += parsed.closed
            for p in parsed:
                stats["india_jobs"] += 1
                kind, label = classify(p["title"], p["desc"])
                if kind in ("fresher", "ambiguous"):
                    old = prev_jobs.get(prefix + p["native_id"])
                    extra = {k: p[k] for k in ("summary", "details") if p.get(k)}
                    new.append({**extra, "id": prefix + p["native_id"], "company": name, "title": p["title"],
                                "city": p["city"], "cities": p["cities"], "country": "IN", "location": p["location"], "source": c["ats"],
                                "experience": label, "experience_ambiguous": kind == "ambiguous",
                                "apply_url": p["apply_url"], "posted_at": p["posted_at"],
                                "first_seen": (old or {}).get("first_seen") or ts, "last_verified": ts})
                else:
                    stats[EXCLUSION_STAT.get(kind, "excluded_no_signal")] += 1
            last_ok = ts  # jobs no longer listed are expired: dropped, not kept
        else:  # keep previous jobs untouched
            new = [j for j in prev_jobs.values() if str(j.get("id", "")).startswith(prefix)]
            last_ok = old_src.get("last_ok")
            listed, skipped = old_src.get("listed", 0), old_src.get("skipped", 0)
        jobs += new
        sources.append({"company": name, "ats": c["ats"], "id": c["id"], "status": "failed" if err else "ok",
                        "count": len(new), "listed": listed, "skipped": skipped, "error": err, "last_ok": last_ok})
    ok = sum(s["status"] == "ok" for s in sources)
    if ok == 0:
        return None
    jobs.sort(key=lambda j: j.get("posted_at") or "", reverse=True)
    jobs.sort(key=lambda j: j.get("posted_at") is None)  # stable: nulls last
    final, merged = dedupe_live(jobs)  # same requisition id or canonical URL; same title+city alone is NOT a duplicate
    stats["duplicates_merged"] = merged
    counts = {a: 0 for a in ("greenhouse", "lever", "ashby")}
    for j in final:
        counts[j["source"]] += 1
    for s in sources:  # count = jobs actually listed after dedupe
        s["count"] = sum(j["id"].startswith(f"{s['ats']}:{s['id']}:") for j in final)
    return {"schema": SCHEMA, "generated_at": ts, "last_verified": ts, "sources": sources,
            "totals": {"jobs": len(final), "fresher": sum(not j["experience_ambiguous"] for j in final),
                       "ambiguous": sum(j["experience_ambiguous"] for j in final), "sources_ok": ok,
                       "sources_failed": len(sources) - ok, "by_source": counts},
            "stats": stats, "jobs": final}


def main(argv=None, now=None, fetch=fetch_json):
    ap = argparse.ArgumentParser(prog="livefeed")
    ap.add_argument("--out", default="docs/live_jobs.json")
    ap.add_argument("--companies", default="livefeed/companies.json")
    a = ap.parse_args(argv)
    with open(a.companies) as f:
        companies = json.load(f)
    out = build(companies, load_previous(a.out), now or datetime.now(timezone.utc), fetch)
    if out is None:
        print("all sources failed; output left untouched", file=sys.stderr)
        return 1
    write_atomic(a.out, out)
    t = out["totals"]
    print(f"wrote {a.out}: {t['jobs']} jobs ({t['fresher']} fresher, {t['ambiguous']} ambiguous), "
          f"{t['sources_ok']} ok / {t['sources_failed']} failed sources")
    return 0

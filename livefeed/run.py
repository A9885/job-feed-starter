"""Fetch all companies, classify, merge with the previous file, write atomically."""
import argparse, json, os, sys, tempfile
from datetime import datetime, timezone
from jobfeed.feed import normalize_city
from livefeed.classify import classify
from livefeed.fetch import build_url, fetch_all, fetch_json
from livefeed.parse import PARSERS

FMT = "%Y-%m-%dT%H:%M:%SZ"


def load_previous(path):
    try:
        with open(path) as f:
            d = json.load(f)
        if d.get("schema") == 1 and isinstance(d.get("jobs"), list) and isinstance(d.get("sources"), list):
            keys = ("id", "company", "title", "city", "source", "apply_url")
            d["jobs"] = [j for j in d["jobs"] if isinstance(j, dict) and all(isinstance(j.get(k), str) for k in keys)]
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
    stats = {"india_jobs": 0, "excluded_senior_title": 0, "excluded_years": 0, "excluded_no_signal": 0}
    for c, (data, err) in zip(companies, results):
        prefix = f"{c['ats']}:{c['id']}:"
        name, new = c["name"], []
        if err is None:
            try:
                parsed, api_name = PARSERS[c["ats"]](data)
                name = api_name or name
            except Exception as e:
                err = f"bad response: {e}"[:200]
        if err is None:
            for p in parsed:
                stats["india_jobs"] += 1
                kind, label = classify(p["title"], p["desc"])
                if kind in ("fresher", "ambiguous"):
                    old = prev_jobs.get(prefix + p["native_id"])
                    new.append({"id": prefix + p["native_id"], "company": name, "title": p["title"],
                                "city": p["city"], "location": p["location"], "source": c["ats"],
                                "experience": label, "experience_ambiguous": kind == "ambiguous",
                                "apply_url": p["apply_url"], "posted_at": p["posted_at"],
                                "first_seen": (old or {}).get("first_seen") or ts, "last_verified": ts})
                else:
                    stats[{"senior": "excluded_senior_title", "years": "excluded_years"}.get(kind, "excluded_no_signal")] += 1
            last_ok = ts  # jobs no longer listed are expired: dropped, not kept
        else:  # keep previous jobs untouched
            new = [j for j in prev_jobs.values() if str(j.get("id", "")).startswith(prefix)]
            last_ok = prev_src.get((c["ats"], c["id"]), {}).get("last_ok")
        jobs += new
        sources.append({"company": name, "ats": c["ats"], "id": c["id"], "status": "failed" if err else "ok",
                        "count": len(new), "error": err, "last_ok": last_ok})
    ok = sum(s["status"] == "ok" for s in sources)
    if ok == 0:
        return None
    jobs.sort(key=lambda j: j.get("posted_at") or "", reverse=True)
    jobs.sort(key=lambda j: j.get("posted_at") is None)  # stable: nulls last
    seen, final = set(), []
    for j in jobs:
        k = (j["company"].strip().lower(), j["title"].strip().lower(), normalize_city(j["city"]).lower())
        if k not in seen:
            seen.add(k)
            final.append(j)
    counts = {a: 0 for a in ("greenhouse", "lever", "ashby")}
    for j in final:
        counts[j["source"]] += 1
    for s in sources:  # count = jobs actually listed after dedupe
        s["count"] = sum(j["id"].startswith(f"{s['ats']}:{s['id']}:") for j in final)
    return {"schema": 1, "generated_at": ts, "last_verified": ts, "sources": sources,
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

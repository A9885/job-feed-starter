"""Fetch all companies, classify, merge with the previous file, write atomically."""
import argparse, json, os, sys, tempfile
from datetime import datetime, timezone
from datetime import timedelta
from livefeed.classify import classify, qualification
from livefeed.dedupe import dedupe_live
from livefeed.fetch import build_url, fetch_all, fetch_json
from livefeed.parse import PARSERS
from livefeed.provenance import apply_url_ok

FMT = "%Y-%m-%dT%H:%M:%SZ"
SCHEMA = 2
# Job lifecycle (documented in docs/DEPLOY.md):
#   fresh   - seen in a fully successful fetch of its own board this run (last_verified = now).
#   stale   - carried over because its board could not give an authoritative answer this run (fetch failed, response
#             malformed/incomplete, or an empty response not yet confirmed); kept with stale=true and its OLD last_verified.
#             A failed or malformed response also resets the consecutive-empty counter (empties must be consecutive).
#   closed  - the board EXPLICITLY says filled/closed/unlisted/past deadline (or the text does): dropped now and never
#             restored by stale carry-forward, even when another row of the same response is malformed.
#   expired - dropped when (a) absent from a fully successful, well-formed response, (b) the board returned a valid empty
#             response EMPTY_CONFIRMATIONS times in a row (any previous board size), or (c) not verified for
#             MAX_UNVERIFIED_DAYS, so a board that fails forever cannot keep ghost vacancies alive.
EMPTY_CONFIRMATIONS = 3
MAX_UNVERIFIED_DAYS = 7
EXCLUSION_STAT = {"senior": "excluded_senior_title", "years": "excluded_years", "closed": "excluded_closed",
                  "negated": "excluded_not_fresher"}


def load_previous(path):
    try:
        with open(path) as f:
            d = json.load(f)
        if d.get("schema") in (1, 2) and isinstance(d.get("jobs"), list) and isinstance(d.get("sources"), list):
            keys = ("id", "company", "title", "city", "source", "apply_url")
            d["jobs"] = [dict(j, cities=j.get("cities") or [j["city"]], country="IN") for j in d["jobs"]
                         if isinstance(j, dict) and all(isinstance(j.get(k), str) for k in keys) and not j.get("experience_ambiguous")]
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


def build(companies, previous, now, fetch=fetch_json, diag=None):
    """-> output dict. If every source failed: the previous snapshot with updated source metadata (not marked fresh), or None
    when there is no valid previous data to preserve."""
    ts = now.strftime(FMT)
    for c in companies:
        build_url(c["ats"], c["id"])  # validates ats + id, raises on bad entries
    prev_jobs = {j.get("id"): j for j in previous["jobs"] if isinstance(j, dict)}
    prev_src = {(s.get("ats"), s.get("id")): s for s in previous["sources"] if isinstance(s, dict)}
    results = fetch_all(companies, fetch)
    jobs, sources = [], []
    stats = {"india_jobs": 0, "excluded_senior_title": 0, "excluded_years": 0, "excluded_no_signal": 0,
             "excluded_closed": 0, "excluded_not_fresher": 0, "excluded_location_conflict": 0, "skipped_malformed": 0,
             "skipped_provenance": 0, "expired_unverified": 0, "duplicates_merged": 0, "excluded_ambiguous": 0}
    diag = [] if diag is None else diag  # uncertain records: never published; caller may pass a list to collect them
    cutoff = (now - timedelta(days=MAX_UNVERIFIED_DAYS)).strftime(FMT)
    for c, (data, err) in zip(companies, results):
        prefix = f"{c['ats']}:{c['id']}:"
        name, new, listed, skipped = c["name"], [], 0, 0
        old_src = prev_src.get((c["ats"], c["id"]), {})
        old_jobs = [j for j in prev_jobs.values() if str(j.get("id", "")).startswith(prefix)]
        streak, status, carry, closed = 0, "ok", err is not None, set()
        if err is None:
            try:
                parsed, api_name = PARSERS[c["ats"]](data)
                name = api_name or name
                listed, skipped = parsed.listed, parsed.skipped
            except Exception as e:
                err, carry = f"bad response: {e}"[:200], True
        if err is None:
            if listed == 0 and (old_jobs or old_src.get("listed", 0) > 0):
                streak = int(old_src.get("empty_streak") or 0) + 1  # consecutive valid empty responses
                if streak < EMPTY_CONFIRMATIONS:
                    status, carry = "incomplete", True
                    err = f"empty response {streak}/{EMPTY_CONFIRMATIONS} (unconfirmed); keeping previous jobs"
            elif parsed.bad:  # a malformed entry may be a still-open job: absence proves nothing, so no expiry this run
                status, carry, streak = "incomplete", True, 0
                err = f"{parsed.bad} malformed entries; expiry suspended, keeping previous jobs"
        if err is None or status == "incomplete":
            stats["skipped_malformed"] += skipped
            stats["excluded_closed"] += parsed.closed
            closed |= {prefix + n for n in parsed.closed_ids}
            stats["excluded_location_conflict"] += parsed.conflicts
            for p in parsed:
                if not apply_url_ok(c["ats"], c["id"], p["native_id"], p["apply_url"]):
                    stats["skipped_provenance"] += 1  # URL names another board/requisition: never show it as Apply
                    continue
                stats["india_jobs"] += 1
                kind, label = classify(p["title"], p["desc"])
                if kind == "ambiguous":  # strict feed: unconfirmed eligibility is never published, only kept for diagnostics
                    stats["excluded_ambiguous"] += 1
                    diag.append({"id": prefix + p["native_id"], "company": name, "title": p["title"], "city": p["city"],
                                 "reason": label, "apply_url": p["apply_url"], "seen": ts})
                elif kind == "fresher":
                    old = prev_jobs.get(prefix + p["native_id"])
                    extra = {k: p[k] for k in ("summary", "details", "details_truncated") if k in p}
                    qual = qualification(p["title"], p["desc"])
                    if qual:
                        extra["qualification"] = qual
                    new.append({**extra, "id": prefix + p["native_id"], "company": name, "title": p["title"],
                                "city": p["city"], "cities": p["cities"], "country": "IN", "location": p["location"], "source": c["ats"],
                                "experience": label, "experience_ambiguous": False,
                                "apply_url": p["apply_url"], "posted_at": p["posted_at"],
                                "first_seen": (old or {}).get("first_seen") or ts, "last_verified": ts})
                else:
                    stats[EXCLUSION_STAT.get(kind, "excluded_no_signal")] += 1
                    if kind == "closed":
                        closed.add(prefix + p["native_id"])
        new = [j for j in new if j["id"] not in closed]  # explicit closure beats an open duplicate with the same requisition id
        if carry:  # not authoritative: previous jobs stay (flagged stale) until they age out
            have = {j["id"] for j in new}
            for j in old_jobs:
                if j["id"] in have or j["id"] in closed or j.get("experience_ambiguous"):  # closed: never restored; ambiguous: no longer published
                    continue
                if (j.get("last_verified") or "") < cutoff:
                    stats["expired_unverified"] += 1
                else:
                    new.append(dict(j, stale=True))
        if err is not None and status == "ok":
            status = "failed"  # fetch error or unusable response
        last_ok = ts if status == "ok" else old_src.get("last_ok")
        if status == "failed":
            listed, skipped = old_src.get("listed", 0), old_src.get("skipped", 0)
            streak = 0  # a failed response breaks the run of consecutive empty responses
        jobs += new
        sources.append({"company": name, "ats": c["ats"], "id": c["id"], "status": status,
                        "count": len(new), "listed": listed, "skipped": skipped, "error": err, "last_ok": last_ok,
                        "empty_streak": streak})
    ok = sum(s["status"] == "ok" for s in sources)  # "failed" and "incomplete" both count as not ok
    jobs.sort(key=lambda j: j.get("posted_at") or "", reverse=True)
    jobs.sort(key=lambda j: j.get("posted_at") is None)  # stable: nulls last
    final, merged = dedupe_live(jobs)  # same requisition id or canonical URL; same title+city alone is NOT a duplicate
    stats["duplicates_merged"] = merged
    counts = {a: 0 for a in ("greenhouse", "lever", "ashby")}
    for j in final:
        counts[j["source"]] += 1
    for s in sources:  # count = jobs actually listed after dedupe
        s["count"] = sum(j["id"].startswith(f"{s['ats']}:{s['id']}:") for j in final)
    # Every board unavailable: persist the attempt (source statuses/errors, last_attempt) on top of the last good snapshot,
    # but DO NOT claim freshness (generated_at / last_verified stay as they were, so the freshness gate still fails) and
    # never replace valid data by an empty or unknown snapshot (None => caller leaves the file untouched).
    degraded = ok == 0
    prev_gen = previous.get("generated_at")
    if degraded and not (isinstance(prev_gen, str) and prev_gen and final):
        return None
    gen = prev_gen if degraded else ts
    ver = (previous.get("last_verified") or prev_gen) if degraded else ts
    return {"schema": SCHEMA, "generated_at": gen, "last_verified": ver, "last_attempt": ts, "sources": sources,
            "totals": {"jobs": len(final), "fresher": sum(not j["experience_ambiguous"] for j in final),
                       "ambiguous": sum(j["experience_ambiguous"] for j in final), "sources_ok": ok,
                       "sources_failed": len(sources) - ok, "by_source": counts},
            "stats": stats, "jobs": final}


def main(argv=None, now=None, fetch=fetch_json):
    ap = argparse.ArgumentParser(prog="livefeed")
    ap.add_argument("--out", default="docs/live_jobs.json")
    ap.add_argument("--companies", default="livefeed/companies.json")
    ap.add_argument("--diagnostics", help="write excluded/uncertain records here (keep OUTSIDE docs/: it is not public data)")
    a = ap.parse_args(argv)
    with open(a.companies) as f:
        companies = json.load(f)
    diag = []
    out = build(companies, load_previous(a.out), now or datetime.now(timezone.utc), fetch, diag)
    if out is None:
        print("all sources failed; output left untouched", file=sys.stderr)
        return 1
    write_atomic(a.out, out)
    if a.diagnostics:
        write_atomic(a.diagnostics, {"generated_at": out["generated_at"], "excluded_ambiguous": diag})
    t = out["totals"]
    if t["sources_ok"] == 0:  # exit 2: metadata persisted, data NOT refreshed (workflow publishes it, then fails the run)
        print(f"all sources unavailable: kept {t['jobs']} stale jobs, wrote attempt metadata to {a.out}", file=sys.stderr)
        return 2
    print(f"wrote {a.out}: {t['jobs']} jobs ({t['fresher']} fresher, {t['ambiguous']} ambiguous), "
          f"{t['sources_ok']} ok / {t['sources_failed']} failed sources")
    return 0

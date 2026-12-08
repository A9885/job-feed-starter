"""Verify every configured company board individually against its real public API.
Usage: python scripts/verify_boards.py [--companies livefeed/companies.json] [--min-ok N]
A board counts as verified only if the request succeeds, the response parses, and it lists at least one vacancy.
Prints one line per board and a summary; exit 1 if fewer than --min-ok (default: all) boards are verified."""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from concurrent.futures import ThreadPoolExecutor
from livefeed.classify import classify
from livefeed.fetch import fetch_json
from livefeed.parse import PARSERS
from livefeed.provenance import apply_url_ok


def check(c, fetch=fetch_json):
    t = time.monotonic()
    r = {"name": c["name"], "ats": c["ats"], "id": c["id"], "ok": False, "listed": 0, "india": 0, "fresher": 0, "bad_url": 0, "error": None}
    try:
        parsed, _ = PARSERS[c["ats"]](fetch(c["ats"], c["id"]))
        rows = list(parsed)
        r.update(listed=parsed.listed, india=len(rows), ok=parsed.listed > 0 and not parsed.bad)
        r["bad_url"] = sum(not apply_url_ok(c["ats"], c["id"], p["native_id"], p["apply_url"]) for p in rows)
        r["fresher"] = sum(classify(p["title"], p["desc"])[0] == "fresher" for p in rows)
        if parsed.listed == 0:
            r["error"] = "board lists no vacancies"
    except Exception as e:
        r["error"] = f"{type(e).__name__}: {e}"[:120]
    r["secs"] = round(time.monotonic() - t, 1)
    return r


def verify(companies, fetch=fetch_json, workers=8):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(lambda c: check(c, fetch), companies))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--companies", default="livefeed/companies.json")
    ap.add_argument("--min-ok", type=int)
    a = ap.parse_args(argv)
    cos = json.load(open(a.companies))
    t = time.monotonic()
    res = verify(cos)
    for r in res:
        print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['ats']:10} {r['id']:14} listed={r['listed']:4} india={r['india']:3} fresher={r['fresher']:2} "
              f"bad_url={r['bad_url']} {r['secs']:5}s {r['error'] or ''}")
    ok = sum(r["ok"] for r in res)
    print(f"{ok} of {len(res)} boards verified in {time.monotonic() - t:.1f}s; "
          f"{sum(r['india'] for r in res)} Indian vacancies seen, {sum(r['fresher'] for r in res)} classified fresher, {sum(r['bad_url'] for r in res)} unverifiable Apply URLs")
    return 0 if ok >= (a.min_ok if a.min_ok is not None else len(res)) else 1


if __name__ == "__main__":
    sys.exit(main())

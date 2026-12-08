# Live fresher feed

Goal: an Indian fresher opens one page and can trust that each listed role is real, India-based, entry-level and applyable.

## Architecture
- `livefeed/companies.json` - directory `{name, ats, id}` (50 boards: Greenhouse 28, Lever 11, Ashby 11; `scripts/verify_boards.py` is the live per-board check). Ids verified 2026-12-08 with real API responses; only boards that answered with a parseable, non-empty list count.
- `livefeed/fetch.py` - stdlib urllib, 20s timeout, 2 retries, 4 workers. URLs are built only from three allow-listed HTTPS API hosts and a validated id.
- `livefeed/parse.py` - one parser per ATS. Validates the response schema (Greenhouse/Ashby `{"jobs":[...]}`, Lever bare list), counts malformed entries, rejects the whole response if >50% are malformed. India detection prefers explicit metadata (Lever `country`, Ashby address country) over city names; an explicit other country ("Hyderabad, Pakistan") beats a city token; "Indiana" never matches. One vacancy with several cities keeps ONE entry with `cities: [...]` (primary `city` first).
- `livefeed/classify.py` - fresher/ambiguous/exclude rules incl. closed text, negation, company-age phrases, graduate eligibility (docstring has the ordered rules).
- `livefeed/dedupe.py`, `livefeed/hosts.py` - dedupe by requisition id or canonical apply URL; trusted Apply hosts (mirrored in index.html, a test keeps them equal).
- `livefeed/run.py` - merge, expiry, dedupe, atomic write. Contract (schema 2): `docs/api-contracts/live-feed.md`.
- `docs/index.html` - static page, Live/Demo tabs loaded independently (10 s abort), schema + field validation, Apply links only to trusted https hosts.
- `.github/workflows/publish.yml` + `docs/DEPLOY.md` - test, refresh (cron/dispatch), Pages artifact deploy, verification. Snapshot persistence is the `live-data` branch.

## Classification (heuristic, explicit evidence only)
- Closed (excluded): Ashby `isListed=false`, Greenhouse past `application_deadline`, or text such as "no longer accepting applications" / "position has been filled". Lever exposes no state field in its public API, so only the text check applies there.
- Negated (excluded): "not for freshers", "no freshers", "not suitable for entry level".
- Excluded by title: senior/staff/lead/principal/manager/director/head/architect and II-IV; "Lead Generation", "Head Start", "Senior Citizen" are not seniority. Intern/trainee/graduate/articleship titles win.
- Years: only requirement sentences count; "10+ years in business", "founded 12 years ago", "our team has 10 years combined", "18+ years of age" do not. First number >= 2, or a range topping out at 5+, excludes.
- Fresher: title/description say fresher/entry level/new grad, "0-N years", or explicit graduate eligibility (2025 batch, recent/fresh graduates, final-year students, pursuing B.Tech/BCA/MBA/CA). "Completed B.Tech" alone is only ambiguous.
- Ambiguous (EXCLUDED from the published feed, counted in `stats.excluded_ambiguous`, reported only as aggregate counts in the optional `--diagnostics` file): any stated minimum above zero and below 2 years ("6 months", "1+ year", "1-3 years"), even when fresher wording appears; degree-completed only; junior/associate title with no years. 2+ years: excluded as `years`. No signal: excluded, counted in `stats`. Published = confirmed only, so `experience_ambiguous` is always false and the validators reject true.

## Failure, empty boards and expiry
- Network/5xx/timeout/bad JSON/wrong response shape = failed source: its previous jobs are kept untouched, never expired.
- A correct-shape empty list expires a board's jobs only after 3 CONSECUTIVE valid empty responses (any board size); before that they are kept, flagged `stale`, and the source is `incomplete`. Any malformed entry also makes the source `incomplete` (expiry suspended). Full lifecycle: docs/DEPLOY.md.
- All sources failing: file untouched, exit code 1. Writes are atomic.
- Dedupe: same `id` or same canonical apply URL (host lowercased, tracking params and fragment stripped). Same title+city with different ids are different requisitions and both stay. Greenhouse `requisition_id` is NOT used as a key (one requisition can have several postings; judgement call).

## Add a company
Find its board token, then verify: `curl -s -o /dev/null -w '%{http_code}' <API url for that ats>` returns 200 and has India jobs. Add `{name, ats, id}` to companies.json, run `python -m livefeed`, read the new rows.

## Run locally
`python -m livefeed` (writes docs/live_jobs.json); `python3 -m http.server --directory docs` to view; `pip install pytest && python -m pytest -q`.

## Honest limitations
- Coverage is the 50 directory boards. Latest local run (2026-12-08): 22 confirmed-fresher jobs from 50/50 boards (1140 Indian vacancies seen), mostly Paytm and Hevo Data; the Ashby boards yield 0. Strictness lowers volume on purpose.
- Detection is heuristic: sentence splitting is regex-based; a mixed company/requirement sentence counts as a requirement (errs toward exclusion). Known miss: a Meesho "Assistant Manager" posting that says "Fresher" is excluded by its title.
- Ambiguous jobs are not confirmed entry-level. Present on the board = open at last fetch, not proof the employer still accepts applications.
- Apply hosts are an explicit list (`livefeed/hosts.py`); a new employer career domain is dropped (counted in `skipped`) until added.
- Scheduled publication (`publish.yml`) is UNVERIFIED: no cron-triggered run has been observed yet; see `docs/DEPLOY.md`.
- Retry/backoff against real 5xx/429 is untested offline.

## Round-3 classifier and location notes
- Experience phrases are read in years or months, with decimals (`1.5 years`, `18 months`). A sentence is MANDATORY when it says required/must/minimum/at least/needs and does not negate it ("is not required" is ignored); "preferred / nice to have / a plus" sentences are ignored. A mandatory 2+ years (or a range topping out at 5+) is `years` even for an Intern title or "Freshers welcome"; a mandatory 1 to <2 years conflicts with fresher wording and is kept as ambiguous (flagged), never confirmed. Every years expression is judged by its OWN modifier: the span between the nearest connectors (`;` `,` and/but/however/though/although/while/whereas/yet) around it, so only that span's required / preferred / "not required" wording applies to it. Hence "3 years not required, but 2 years of experience required" is a mandatory 2 years. An intern/fresher title with any stated 1+ years that is not clearly negated or preferred is flagged ambiguous. A span that is both negated and mandatory ("minimum 3 years ... is not required") is unclear and never confirms a fresher (ambiguous). Known limits: connector splitting is regex-based; a modifier on the far side of a connector ("Must have Python, SQL and 2 years") leaves the expression merely 'stated' (still excluded for non-fresher titles, flagged ambiguous for fresher ones); a requirement split across sentences is missed.
- A single location string that claims India and a non-India place ("Delhi, NY, India", "Hyderabad, Pakistan, India") is contradictory: the vacancy is quarantined (not published) and counted in `stats.excluded_location_conflict`; evidence is never resolved by precedence.
- Contract wording only suppresses a months expression when it sits in that expression's own span ("6 months contractual"); "Minimum 24 months of experience required, and this is a fixed-term contract" is a mandatory 24 months. Lever closure text is read from `description`/`additional` (HTML) as well as the plain fields; HTML-only Lever descriptions are also used for classification and the summary.

## FresherFeed 2.0 notes
- Pagination: none needed. Greenhouse (`?content=true`), Lever (`?mode=json`) and Ashby return a board's whole list in one response; the Lever response is the largest (Veeva: 881 postings). Timeouts, 5xx/429 retries with `Retry-After`, malformed JSON and per-board failure isolation are in `livefeed/fetch.py` / `run.py`.
- Concurrency for 50 boards: 4 worker threads, measured 31-33 s for a full run (slowest board ~23 s: Paytm), against the 480 s soft budget and 9-minute hard step limit. No change needed; if boards grow past ~200 raise `workers` in `fetch_all`.
- Apply URL board slug is compared case-insensitively (Ashby serves `/Tekion/...` for board `tekion`); the requisition id stays exact.
- `python scripts/verify_boards.py` checks every configured board individually against its real API (exit 1 unless all are verified).
- Categories on the site are derived in the browser from job titles (keyword rules); they are not part of the data file.
- Diagnostics artifact: the publish workflow uploads `diagnostics.json` (7 days) with COUNTS only: total excluded, per company, per reason class. No titles, URLs, description text, credentials or personal data. Anyone with repository read access can download workflow artifacts (for a public repository: any signed-in GitHub user), so it is not secret, it simply holds nothing sensitive. It is written outside `docs/`/`_site`, so it is never part of the Pages artifact.
- Strict-2 policy marker: snapshots carry `"policy": "strict-2"`. A snapshot without it (or with ambiguous vacancies) is LEGACY: validators reject it, `load_previous` carries nothing over from it, and a push run regenerates it with the strict classifier (`scripts/snapshot_gate.py`). If regeneration fails the refresh job fails, the deploy job does not run, and the previous Pages deployment stays.

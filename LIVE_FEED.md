# Live fresher feed

Goal: an Indian fresher opens one page and can trust that each listed role is real, India-based, entry-level and applyable.

## Architecture
- `livefeed/companies.json` - directory `{name, ats, id}` (20 boards: Greenhouse 12, Lever 5, Ashby 3). Ids were verified on 2026-12-08 (HTTP 200 and parsed live); Greenhouse display names come from the API's `company_name`.
- `livefeed/fetch.py` - stdlib urllib, 20s timeout, 2 retries with backoff, 4 workers, descriptive UA with no personal info. URLs are built only from the three allow-listed HTTPS hosts and a validated id (`^[A-Za-z0-9_-]+$`); nothing URL-like is read from companies.json.
- `livefeed/parse.py` - one parser per ATS plus India detection (word-boundary "India" + city list; "Indiana" does not match; Lever `country=IN`; Ashby address country).
- `livefeed/classify.py` - fresher/ambiguous/exclude rules (docstring has the details).
- `livefeed/run.py` - merge, expiry, dedupe, atomic write. Output contract: `docs/api-contracts/live-feed.md`.
- `docs/index.html` - static page, Live/Demo tabs, textContent only, http(s)-only Apply links.
- `.github/workflows/refresh-live-jobs.yml` - cron `*/30 * * * *` + manual dispatch, commits `docs/live_jobs.json` when it changed.

## Classification (heuristic, explicit evidence only)
- Excluded: senior/staff/lead/principal/manager/director/head/architect-type titles (and roman numerals II-IV), stated years with first number >= 2, ranges topping out at 5+. Exception: an intern/trainee/graduate title wins.
- Fresher: intern/trainee/graduate/new grad/entry level/fresher/apprentice in title, or such phrases or "0-N years" in the description.
- Ambiguous (shown with a visible "Experience not stated - check posting" or "not clearly entry level" flag): "1+ year"/"1-3 years", or junior/associate-type title with no stated years.
- No signal: excluded (counted in `stats`), never guessed.

## Failure and expiry
- A company whose fetch fails (network/5xx/timeout/bad JSON) keeps its previous jobs unchanged; the failure is recorded in `sources`. A job is never expired on a failed fetch.
- A job missing from a successful fetch of its own board is expired: dropped from the file (no expired list).
- All sources failing: file untouched, exit code 1. Writes are atomic (temp file + `os.replace`).

## Add a company
Find its board token, then verify: `curl -s -o /dev/null -w '%{http_code}' <API url for that ats>` returns 200 and has India jobs. Add `{name, ats, id}` to companies.json, run `python -m livefeed`, read the new rows.

## Run locally
`python -m livefeed` (writes docs/live_jobs.json); `python3 -m http.server --directory docs` to view; `pip install pytest && python -m pytest -q`.

## Honest limitations
- Coverage is only the 20 directory companies, not "all jobs in India". First run: 25 jobs (12 fresher, 13 ambiguous), mostly Paytm; Ashby boards yielded 0 qualifying jobs.
- Detection is heuristic and description-dependent: no negation handling ("not for freshers"), company-history years can look like requirements (errs toward excluding). Known miss: a Meesho "Assistant Manager" posting that says "Fresher" is excluded by its title.
- Ambiguous jobs are not confirmed entry-level.
- Posting present on the board means open at last fetch, not that the employer is still accepting applications.
- GitHub cron can be delayed or skipped, and scheduled workflows in public repos are disabled after 60 days of repo inactivity (whether the bot's own commits count as activity is unverified). The page is a static snapshot, often 30+ min old; it warns after 2 h.
- The file changes every run (timestamps), so the workflow makes a commit about every 30 min.
- Retry/backoff against real 5xx/429 is untested (offline tests cover per-company failure only). The workflow was only YAML-parsed locally, never run; repo Actions write permission and branch protection were not checked.
- `render.yaml` backend still serves only the fictional dataset and is not deployed.
- Browser checks were headless-Chrome screenshots/DOM dumps; clicks, keyboard, stale banner, failed-sources details and a true mobile viewport were not exercised.

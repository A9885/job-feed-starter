# job-feed-starter (practice repo for a hiring task)

A small stdlib-only Python job feed. `jobfeed/feed.py` cleans `data/jobs.json` (325 fictional posts) into a fresher-only feed. Task: `ISSUE.md`.
Run the tests: `pip install pytest && python -m pytest -q`.

- Frontend (GitHub Pages): https://a9885.github.io/job-feed-starter/
- API (fictional demo data, Render free tier, first request ~30s): https://job-feed-starter-9tyq.onrender.com/jobs?city=Pune&q=analyst
- `GET /version` returns the deployed commit (`RENDER_GIT_COMMIT`), `GET /health` returns ok. Local: `python -m jobfeed.server`.

## Screenshots (production, 9 Dec 2026)
![Home](docs/screenshots/home-desktop.png)
![Jobs with city, state, work-mode, employment-type, category and company filters](docs/screenshots/jobs-desktop.png)

## How it works
```
cron-job.org (every 30 min) -> GitHub Actions `publish` -> livefeed (fetch, parse, classify, dedupe) -> validate -> Pages
```
1. **Fetch** (`livefeed/fetch.py`): public Greenhouse, Lever and Ashby board APIs for the 50 companies in `livefeed/companies.json`. Only allow-listed HTTPS hosts; a failed board keeps its previous jobs.
2. **Parse and place** (`livefeed/parse.py`, `livefeed/location.py`): India only. All 36 states and UTs and 110 cities are recognised. A state alone never invents a city ("Goa, India" is state Goa, city unspecified); genuine multi-city vacancies keep every city.
3. **Classify** (`livefeed/classify.py`): strict-2 fresher policy. A job is published only with explicit evidence (fresher, intern, trainee, graduate eligibility, 0-N years). Closed, negated, senior, or 2+ years roles and anything ambiguous are excluded, never guessed.
4. **Qualifications**: shown as Requires / Requires (alternatives accepted) / Preferred / "Mentioned, not stated as a requirement". A degree is "required" only when its mandatory meaning is unambiguous; "MBA is not required" or "neither required nor preferred" is never shown as a requirement. Qualification display never affects fresher eligibility.
5. **Validate and publish**: `scripts/validate_snapshot.py` must pass (schema 2, freshness, source health); the same rules run in the browser. The workflow deploys `docs/` to Pages and checks the public file's `generated_at` and sha256. A refresh younger than 20 minutes is skipped, and the last known good snapshot is always kept.
6. **Programmes**: `docs/programmes.json` lists official graduate and early-careers pages (verified by `scripts/verify_programmes.py`). They are shown separately and are never counted as vacancies. Some employer sites block automated checks; those are listed only if their page verifies.
7. Nothing is fabricated: no vacancy appears unless a company board returned it.

## Live feed
`python -m livefeed` pulls real vacancies from public Greenhouse/Lever/Ashby boards listed in `livefeed/companies.json`, keeps explicit fresher/intern/entry-level roles in India, and writes `live_jobs.json` (schema 2, contract in `docs/api-contracts/live-feed.md`). Rules and limits: `LIVE_FEED.md`.

## Deployment architecture (details and owner steps: `docs/DEPLOY.md`)
- Pages: `.github/workflows/publish.yml` runs tests, optionally refreshes the live snapshot (triggered every 30 min by cron-job.org via workflow_dispatch, see `docs/EXTERNAL_SCHEDULER.md`; GitHub's own cron is unreliable), validates it (`scripts/validate_snapshot.py`), deploys `docs/` as a Pages artifact, then checks the public file's `generated_at` and sha256.
- Snapshot persistence: the orphan branch `live-data` (one commit, only `live_jobs.json`). `main` stays code-only, so data refreshes do not redeploy Render. `docs/live_jobs.json` on main is a seed.
- Render: service created by hand, auto-deploys from main (recommended setting: "After CI Checks Pass"). Post-deploy check: `verify-render.yml` (scheduled, non-blocking) and `scripts/verify_render.py` compare `/version` with main. `scripts/compare_api.py` diffs local vs deployed `/jobs` for identical queries.
- `ci.yml` runs tests on pull requests and non-main branches.

## Limitations
- GitHub's native cron is best-effort; the external scheduler (cron-job.org) is what keeps the snapshot fresh. Render does not auto-deploy reliably: deploy the latest commit manually after merges.
- Yield is small by design (about 17 confirmed fresher vacancies on 9 Dec 2026): only explicit evidence counts.
- Live coverage is 50 verified company boards (strict fresher-only feed); classification is heuristic. Actions are pinned to major versions, not SHAs. The Render free tier cold-starts.

# job-feed-starter (practice repo for a hiring task)

A small stdlib-only Python job feed. `jobfeed/feed.py` cleans `data/jobs.json` (325 fictional posts) into a fresher-only feed. Task: `ISSUE.md`.
Run the tests: `pip install pytest && python -m pytest -q`.

- Frontend (GitHub Pages): https://a9885.github.io/job-feed-starter/
- API (fictional demo data, Render free tier, first request ~30s): https://job-feed-starter-9tyq.onrender.com/jobs?city=Pune&q=analyst
- `GET /version` returns the deployed commit (`RENDER_GIT_COMMIT`), `GET /health` returns ok. Local: `python -m jobfeed.server`.

## Live feed
`python -m livefeed` pulls real vacancies from public Greenhouse/Lever/Ashby boards listed in `livefeed/companies.json`, keeps explicit fresher/intern/entry-level roles in India, and writes `live_jobs.json` (schema 2, contract in `docs/api-contracts/live-feed.md`). Rules and limits: `LIVE_FEED.md`.

## Deployment architecture (details and owner steps: `docs/DEPLOY.md`)
- Pages: `.github/workflows/publish.yml` runs tests, optionally refreshes the live snapshot (cron at :07 and :37 + manual), validates it (`scripts/validate_snapshot.py`), deploys `docs/` as a Pages artifact, then checks the public file's `generated_at` and sha256.
- Snapshot persistence: the orphan branch `live-data` (one commit, only `live_jobs.json`). `main` stays code-only, so data refreshes do not redeploy Render. `docs/live_jobs.json` on main is a seed.
- Render: service created by hand, auto-deploys from main (recommended setting: "After CI Checks Pass"). Post-deploy check: `verify-render.yml` (scheduled, non-blocking) and `scripts/verify_render.py` compare `/version` with main. `scripts/compare_api.py` diffs local vs deployed `/jobs` for identical queries.
- `ci.yml` runs tests on pull requests and non-main branches.

## Limitations
- Scheduled (cron) publication is UNVERIFIED until `gh run list --workflow=publish.yml --event schedule` shows a successful run; GitHub cron is best-effort.
- The workflow, Pages artifact deploy and Render checks have not been run yet; they need the owner steps in `docs/DEPLOY.md`.
- Live coverage is 50 verified company boards (strict fresher-only feed); classification is heuristic. Actions are pinned to major versions, not SHAs. The Render free tier cold-starts.

# job-feed-starter (practice repo for a hiring task)

A small Python job feed. `jobfeed/feed.py` cleans `data/jobs.json` (325 fictional posts) into a fresher-only feed.
Run the tests: `pip install pytest && pytest -q`. Three tests fail today. See `ISSUE.md`.

## Live feed
`python -m livefeed` pulls real vacancies from public Greenhouse/Lever/Ashby boards of the companies in `livefeed/companies.json`, keeps explicit fresher/intern/entry-level roles in India, and writes `docs/live_jobs.json`. A GitHub Actions cron refreshes it. The page in `docs/` has Live and Demo (fictional) tabs. Details and limits: `LIVE_FEED.md`.

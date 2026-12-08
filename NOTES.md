# Notes
- Broke: `min_years` read the LAST number ("0-2 yrs" -> 2, "1-3 years" -> 3), so freshers were dropped. Now reads the first.
- Broke: `normalize_city` alias lookup was case-sensitive ("Bangalore" missed). Now lowercases first.
- Broke: `dedupe` key was case-sensitive and used the raw city. Now lowercased company/title + normalized city (URL not in key, so utm params don't matter).
- Added: `search()` in feed.py (city alias/case-insensitive, title substring, newest first) + `tests/test_search.py`.
- Added: `jobfeed/server.py`, stdlib `http.server`, `GET /jobs?city=&q=&fresher_only=`. Run: `python -m jobfeed.server`.
- Threw away: frameworks (Flask/FastAPI) - not needed for one endpoint.
- Also added `docs/` (static page + `jobs.json` built from `search(load())`); task said ONE track, backend is the main one. Page: https://a9885.github.io/job-feed-starter/. API (fictional data, Render free tier, ~30s cold start): https://job-feed-starter-9tyq.onrender.com/jobs?city=Pune&q=analyst. Freshers judged on experience field alone; titles like "Senior ... / Fresher" are trusted as data.
- Limits: dedupe keeps first seen, not newest (judgement call); no pagination; unparseable experience strings are excluded.
- QA fix: `search`/`fresher_feed` now filter freshers BEFORE dedupe (a non-fresher twin listed first hid 12 fresher posts); `dedupe` itself is unchanged. Live feed, deploy, QA remediation: LIVE_FEED.md, docs/DEPLOY.md, README.md.

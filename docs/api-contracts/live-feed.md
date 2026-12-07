# Contract: docs/live_jobs.json (produced by `python -m livefeed`, consumed by docs/index.html)

North star: an Indian fresher opens one page and trusts every listed role is real, India-based, entry-level and applyable.

```jsonc
{
  "schema": 1,
  "generated_at": "2026-12-08T10:00:00Z",   // UTC ISO, end of the run that wrote the file
  "last_verified": "2026-12-08T10:00:00Z",  // newest time at least one board was fetched OK
  "sources": [                              // one per companies.json entry
    {"company":"Groww","ats":"greenhouse","id":"groww",
     "status":"ok|failed","count":3,        // count = jobs listed from this company in this file
     "error":null,                          // string when failed
     "last_ok":"2026-12-08T10:00:00Z"}      // last successful fetch (null if never)
  ],
  "totals": {"jobs":0,"fresher":0,"ambiguous":0,"sources_ok":0,"sources_failed":0,
             "by_source":{"greenhouse":0,"lever":0,"ashby":0}},
  "stats": {"india_jobs":0,"excluded_senior_title":0,"excluded_years":0,"excluded_no_signal":0},  // this run's counts, informational only
  "jobs": [{
    "id":"greenhouse:groww:4970739101",     // ats:board id:native id
    "company":"Groww","title":"...",
    "city":"Bengaluru",                     // normalized (jobfeed.feed.normalize_city) or "India"/"Remote (India)" if no city
    "location":"Bengaluru-VTP, India",      // raw text from ATS
    "source":"greenhouse|lever|ashby",
    "experience":"Internship",              // human label; never invented
    "experience_ambiguous":false,           // true => no explicit evidence, shown with a visible flag
    "apply_url":"https://...",              // official URL from the ATS payload, https only
    "posted_at":"2026-09-14T07:49:28Z|null",
    "first_seen":"...Z","last_verified":"...Z"   // per job; last_verified frozen when its board fails
  }]
}
```
Rules: jobs no longer listed by a successfully fetched board are expired (dropped). A failed board keeps its previous jobs unchanged (status failed, last_ok preserved). Every `jobs[]` item is India-located and either explicit-fresher or ambiguous-junior (see LIVE_FEED.md). Jobs sorted newest `posted_at` first (nulls last). Frontend must treat all strings as untrusted (textContent only) and render only http(s) apply URLs. Missing/invalid file => frontend falls back to Demo view.

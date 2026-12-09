# Contract: docs/live_jobs.json (produced by `python -m livefeed`, consumed by docs/index.html)

North star: an Indian fresher opens one page and trusts every listed role is real, India-based, entry-level and applyable.

```jsonc
{
  "schema": 2,   // v2: adds job.cities/country, sources[].listed/skipped, stats.excluded_closed/not_fresher/skipped_malformed. v1 files are rejected by the frontend.
  "generated_at": "2026-12-08T10:00:00Z",   // UTC ISO, end of the run that wrote the file
  "last_verified": "2026-12-08T10:00:00Z",  // newest time at least one board was fetched OK
  "sources": [                              // one per companies.json entry
    {"company":"Groww","ats":"greenhouse","id":"groww",
     "status":"ok|failed|incomplete","empty_streak":0,"count":3,        // REQUIRED; must equal the published jobs whose id starts ats:id: (validated)
     "listed":120,                          // raw jobs the board returned (any country); 0 = genuinely empty board
     "skipped":0,                           // entries dropped as malformed / non-https / untrusted host
     "error":null,                          // string when failed
     "last_ok":"2026-12-08T10:00:00Z"}      // last successful fetch (null if never)
  ],
  "totals": {"jobs":0,"fresher":0,"ambiguous":0,"sources_ok":0,"sources_failed":0,
             "by_source":{"greenhouse":0,"lever":0,"ashby":0}},  // by_source REQUIRED with all 3 keys, equal to published jobs per ATS; sources unique by (ats,id); sum(count)=jobs
  "stats": {"india_jobs":0,"excluded_senior_title":0,"excluded_years":0,"excluded_no_signal":0,
            "excluded_closed":0,"excluded_not_fresher":0,"skipped_malformed":0,"duplicates_merged":0},  // this run's counts, informational only
  "jobs": [{
    "id":"greenhouse:groww:4970739101",     // ats:board id:native id
    "company":"Groww","title":"...",
    "city":"Bengaluru",                     // PRIMARY city (== cities[0]); normalized or "India"/"Remote (India)" if no city
    "cities":["Bengaluru","Pune"],          // NEW v2: every Indian city of the vacancy, non-empty, unique, cities[0]==city
    "country":"IN",                         // NEW v2: always "IN" (only India jobs are listed)
    "location":"Bengaluru-VTP, India",      // raw text from ATS
    "source":"greenhouse|lever|ashby",
    "experience":"Internship",              // human label; never invented
    "experience_ambiguous":false,           // always false: unconfirmed eligibility is never published (validators reject true)
    "apply_url":"https://...",              // official URL from the ATS payload, https only
    "posted_at":"2026-09-14T07:49:28Z|null",
    "first_seen":"...Z","last_verified":"...Z",  // per job; last_verified frozen when its board fails
    "summary":"...",                        // OPTIONAL (additive, schema stays 2): plain text <= 220 chars, word-boundary cut + "…"
    "details":"..."                         // OPTIONAL: plain text <= 1500 chars, paragraphs separated by "\n\n"
  }]
}
```
Rules: jobs no longer listed by a successfully fetched board are expired (dropped). A failed board keeps its previous jobs unchanged (status failed, last_ok preserved). Every `jobs[]` item is India-located and either explicit-fresher or ambiguous-junior (see LIVE_FEED.md). Jobs sorted newest `posted_at` first (nulls last). Frontend must treat all strings as untrusted (textContent only) and render only http(s) apply URLs. Missing/invalid file => frontend falls back to Demo view.


## v2 additions (QA remediation)
- City filter: a job matches city C if `C in job.cities`. One requisition is ONE entry (same `id`), never one per city.
- Frontend validation: `schema === 2`; each job needs string id/company/title/city/apply_url/last_verified, `cities` array of strings (fall back to `[city]`), boolean experience_ambiguous. Drop (console.warn + visible "N entries skipped") otherwise.
- Apply URL: https only AND exact host in the trusted list `livefeed/hosts.py` TRUSTED_HOSTS (mirrored by the `TRUSTED_HOSTS` constant in docs/index.html; a test keeps them equal). The backend already drops off-list URLs, the frontend re-checks.
- Dedupe (backend): same `id` (ats:board:native id) OR same canonical apply URL (host lowercased, utm_*/gclid/fbclid/ref/gh_src/lever-source etc. and fragment stripped) = same job. Same title+city with different id/URL = different requisitions, both kept.
- Staleness: banner "feed is over N hours old" when generated_at is older than 2 h, re-evaluated every 60 s while the page is open.
- Empty board policy: a valid empty list keeps the board's previous jobs (stale, source `incomplete`) until 3 consecutive empty responses confirm it; `empty_streak` counts them. Malformed entries (`incomplete`) suspend expiry for that board.
- `summary` / `details` (optional, additive; old files without them are valid): derived only from the ATS description text (Greenhouse escaped HTML, Lever descriptionPlain + lists + additionalPlain, Ashby descriptionPlain, falling back to descriptionHtml), tags/script/style stripped, entities decoded, whitespace normalised. Never paraphrased; omitted when the source has no description. Never HTML. Truncated source text, so quality varies by company. Frontend: card shows `summary` (3-line clamp) and a "View full details" toggle only when `details` is longer than `summary`; the Apply button is labelled "Apply Now". Demo cards have neither field. Validator caps: 220 / 1500 chars, no tags.

Round-2 additions (all optional job fields are additive to schema 2): `details_truncated` (bool: `details` is an excerpt), `qualifications` (1-4 `{kind, text}` entries, one per kind: `required`, `alternative` ("or equivalent" preserved), `preferred`, `unspecified`; text <= 80 plain chars, the posting's own wording; replaces the legacy `qualification` string, which still validates and renders as a neutral "Qualification: ..."), `stale` (bool: carried over, not re-verified this run). Required and validated: `country == "IN"`, UTC `Z` timestamps (`first_seen`, `last_verified`, `posted_at` or null), boolean `experience_ambiguous`, unique non-empty `cities` with `cities[0] == city`, `id = <source>:<board>:<requisition>`, and an `apply_url` whose host AND path/`gh_jid` name that board and requisition (`livefeed/provenance.py`, mirrored in the frontend). The backend validator (`scripts/validate_snapshot.py`) and `docs/index.html` apply the same rules.

Round-3 additions: top-level `last_attempt` (UTC; when every board was unavailable `generated_at`/`last_verified` are NOT advanced, only `last_attempt` and the source statuses). A job whose `last_verified` is older than 7 days is invalid (backend validator) and skipped by the frontend; Apply is withheld for it. `apply_url` rules, identical in `livefeed/provenance.py`, `scripts/validate_snapshot.py` and `docs/index.html`: https, no credentials, default port only (none or 443), no backslash / dot-segment / `%` in the path, and per ATS: lever `jobs.lever.co/<board>/<id>`; ashby `jobs.ashbyhq.com/<board>/<id>`; greenhouse an ATS host with path exactly `/<board>/jobs/<id>`, or the employer host bound to THAT board in `livefeed/hosts.py` `EMPLOYER_HOSTS` with every `gh_jid` equal to `<id>` (an Elastic vacancy pointing at careers.airbnb.com is rejected). Parity of backend and frontend is enforced by `tests/fixtures/schema_cases.json`, run against both (`tests/test_schema_parity.py`).

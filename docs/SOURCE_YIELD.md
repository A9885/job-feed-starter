# Source yield (measured 2026-12-08, FresherFeed 3.0 stage 3)

"Fresher" = passes the strict-2 classifier. Counts are vacancies the adapter returned for India, then classified.

| Source | Verified boards | India vacancies | Confirmed fresher | Access / notes |
|---|---|---|---|---|
| Greenhouse + Lever + Ashby (existing 50) | 50 | 1,139 | 17 | public JSON APIs, no key; parse 11 s for all 50 |
| Same ATSs, 40 further verified boards | 40 | 37 | 0 | boards are valid but list almost no India roles |
| SmartRecruiters public Posting API (8 companies with India roles) | 8 (Bosch truncated at the 150-detail cap) | 220 read | 1 (Sutherland) | no key; list has no description, one detail GET per promising posting; Bosch alone took 55 s |
| National Career Service (ncs.gov.in) | 0 | n/a | n/a | JavaScript single-page app, no robots.txt, no documented public API: not integrated |
| Apprenticeship India (apprenticeshipindia.gov.in) | 0 | n/a | n/a | sitemap lists login pages only, robots.txt disallows candidate areas, no public feed found: not integrated |
| NATS (nats.education.gov.in) | 0 | n/a | n/a | robots.txt 404, no API found: not integrated |
| Workday | 0 | n/a | n/a | per-tenant, no uniform public API: not investigated further |
| Large employer career sites (63 domains probed) | 5 exposed a supported ATS link | | | most returned HTTP 4xx to an automated client; not bypassed |

End-to-end (50 boards + 3 SmartRecruiters): 53 of 53 sources ok, 18 fresher vacancies, 60 s wall clock, snapshot passes the strict validator.

Ranking by eligible yield per board: existing 50 (0.34) > SmartRecruiters (0.13) > extra 40 Greenhouse/Lever/Ashby (0.00).
Reaching 100+ eligible vacancies is NOT supported by any source verified so far; weakening eligibility to get there is out of scope.

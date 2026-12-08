# Deploy and operations

## Architecture

```
cron 7,37 (every 30 min) / manual / push to main
        |
   publish.yml (concurrency group "pages", one at a time)
        |
   test --> refresh (schedule/manual only) --> deploy (main ONLY) --> verify (Pages checksum)
              |  python -m livefeed                |
              |  validate_snapshot                 +--> GitHub Pages (artifact, not a branch)
              v
   branch live-data (orphan, 1 force-pushed commit, only live_jobs.json)

push to main --> [checks: ci/publish `test`, Pages deploy/verify] --> Render auto-deploy ("After CI Checks Pass")

verify-render.yml (hourly + manual; NOT on push/PR): one fast GET /version vs main HEAD; "not deployed yet" within 20 min = pending
```

## Render gate: no circular dependency

Render's "After CI Checks Pass" waits for every check on the pushed commit. Nothing in `publish.yml`/`ci.yml` waits for Render
(the old `verify-render` job did, which would deadlock the deploy it was waiting for). Pre-deploy gate = `test` (+ Pages
deploy/verify, which finish without Render). Post-deploy verification is `verify-render.yml`, on its own clock, single request,
with a 20-minute grace for young commits so it can never be the thing a deploy waits on. Manual poll when you want to block:
`python scripts/verify_render.py --url ... --commit "$(git rev-parse origin/main)"`.

## Pages deploys: main only (mandatory protection)

`deploy` has `if: github.ref == 'refs/heads/main'` plus a first step that fails otherwise, so `workflow_dispatch` from a branch
cannot publish. The workflow condition is not a security boundary on its own: ALSO set the environment rule below (step c is
MANDATORY, not optional) so GitHub itself refuses `github-pages` deployments from any other branch.

## Migration to the strict 2.0 policy, and publication paths

| Trigger | refresh job | deploy job |
|---|---|---|
| schedule (every 30 min), manual `workflow_dispatch` | always regenerates, validates strictly, force-pushes live-data | deploys that fresh snapshot (age <= 1 h) |
| push to main | `scripts/snapshot_gate.py` inspects the published live-data snapshot: valid -> nothing to do; missing/legacy/invalid -> regenerate with the strict classifier and publish | deploys the fresh snapshot, or live-data as is when it already validates strictly |
| any trigger, regeneration fails | job fails (exit 1, or exit 2 when every board is down) | does NOT run: the previous Pages deployment stays online |

A legacy snapshot (no `"policy": "strict-2"`, or ambiguous vacancies) is never relabelled: `load_previous` ignores its jobs, every vacancy must be re-read from its board and re-classified, and the validator refuses the old file at every stage. Diagnostics artifact access: workflow artifacts are readable by anyone with repository-read access (any signed-in GitHub user for a public repository); the file holds aggregate counts only.

## Refresh time budget (soft deadline, hard step timeout)

`livefeed/fetch.py` has a SOFT deadline of 480 s for the whole fetch: no request or retry starts after it, each socket
timeout is capped by the time left, the response body is read in chunks with the deadline checked between chunks, and a
`Retry-After`/backoff wait that would cross it is refused (the board then keeps its previous jobs). It is **not a hard
deadline**: one socket operation already in flight can overrun by up to its 20 s timeout, plus JSON parsing. Actual worst case
is therefore about 480 s + 20 s + parse (well under 9 minutes). The hard stop is the workflow step `timeout-minutes: 9`
(job limit 10, leaving time for validate/push). Python cannot safely kill a blocked urllib call in a worker thread, so a
strict in-process deadline was not attempted.

## Job lifecycle (active / stale / closed / expired)

| State | When |
|---|---|
| active (fresh) | seen in a fully successful, well-formed fetch of its board this run (`last_verified` = now) |
| stale (`stale: true`, old `last_verified`) | board could not answer authoritatively: fetch failed, response malformed, **any malformed entry** (source `incomplete`, expiry suspended), or a valid empty response not yet confirmed |
| closed (dropped, never restored) | each record goes through Stage A (identity + lifecycle: needs only the requisition id; records unlisted / past deadline / filled-or-closed text) BEFORE Stage B (publication validation of URL, location, required fields). A confirmed closure is therefore kept even when its Apply URL, location, title or optional fields are missing or invalid, and a closed record is not counted as malformed. Closure is also read from the description text of records that fail validation; and a closed record beats an open duplicate with the same requisition id. The board explicitly says filled / closed / unlisted / past deadline (Ashby `isListed:false`, Greenhouse `application_deadline`, "position has been filled" text). Stale carry-forward skips these ids even when another row is malformed or the next fetch fails |
| expired (dropped) | absent from a fully successful response; OR **3 consecutive valid empty responses** (any previous board size; about 90 min at the 30-min cadence); OR not verified for 7 days (a board that fails forever cannot keep ghost vacancies) |

Empties must be consecutive AND successful: a failed or malformed (incomplete) response resets `sources[].empty_streak` to 0, as does any non-empty well-formed response. If every board is unavailable, the last good snapshot is written back with source statuses/errors and `last_attempt` but `generated_at`/`last_verified` are NOT advanced (exit code 2; the workflow publishes it to live-data, skips the Pages deploy and fails the run); with no valid previous data, or when everything would age out to an empty list, the file is left untouched. An open page re-evaluates the 7-day limit on its 60 s tick, on `visibilitychange`, and immediately before an Apply press/click/middle-click: Apply is disabled in place (same element, so focus and expanded details survive). The frontend and `validate_snapshot.py` both reject a job whose `last_verified` is older than 7 days, and the page withholds Apply for any such record. `incomplete` and `failed` sources both count
as not ok (`sources_failed`).

## Remaining hidden-test risk (original assignment)

Public signatures are unchanged and `tests/test_feed.py` / `tests/test_search.py` are byte-identical to the originals. Judgement
calls ISSUE.md does not fix: (1) `search`/`fresher_feed` filter freshers BEFORE dedupe (demo = 176 rows; filter-after would give
164, `dedupe` itself is unchanged); (2) `search` sorts by `posted_on` descending with a stable tie order; (3) `min_years` returns
None for unparseable text (excluded), maps months to years (6 months -> 0) and a graduation year ("2025 batch") to 0, never to
2025. A hidden test asserting the dedupe-first row count or the old first-number behaviour on odd strings would disagree.

- main is code only. docs/live_jobs.json on main is a hand-committed seed/fallback.
- Bot data commits go to `live-data` with GITHUB_TOKEN, so they trigger nothing (no Render redeploy, no CI).
- Pages is built from `docs/` with `live_jobs.json` replaced by the freshest snapshot.
- `ci.yml` covers PRs and non-main branches; `publish.yml` `test` covers main.

## Why scheduled runs may not have been seen (UNVERIFIED)

- Only one run existed (manual); `gh run list --workflow=refresh-live-jobs.yml --event schedule` was empty when checked, and the repo was under 90 minutes old.
- GitHub cron is best-effort; new repos often see the first scheduled run delayed. Not confirmed as the cause.
- 2026-12-08 evidence: the old `refresh-live-jobs` cron (`*/30`) DID fire once (07:00Z, success), so schedules work on this repo; the new `publish` (`*/30`) and `verify-render` (`:17`) had no schedule run after 4+ h. Root cause not established. Mitigation: publish moved to `7,37` (off the :00/:30 peaks).
- Fallback if cron stays silent (not implemented; needs a token only the owner can create): a free external scheduler (e.g. cron-job.org) POSTing `workflow_dispatch` to `/repos/A9885/job-feed-starter/actions/workflows/publish.yml/dispatches` with a fine-grained PAT limited to Actions: write on this repo. `concurrency: pages` already serialises overlapping runs, and a failed refresh blocks deploy so the last-known-good snapshot stays.
- Schedules auto-disable after 60 days without repo activity (bot commits to live-data may not count; UNVERIFIED).
- **Scheduled publication is UNVERIFIED until `gh run list --workflow=publish.yml --event schedule` shows a successful run.**
- The legacy Pages build ran for bot commits (internally triggered); `[skip ci]` only suppressed push workflows. This design removes both bot commits on main and that dependency.
- Limitation: actions are pinned by major version, not commit SHA.

## Owner one-time steps (only the repo owner can do these)

(a) Create `live-data` from the seed without touching your working tree (run in the repo; the seed is a real schema-2 run and is replaced by the first refresh):

```bash
git fetch origin main
BLOB=$(git show origin/main:docs/live_jobs.json | git hash-object -w --stdin)
TREE=$(printf '100644 blob %s\tlive_jobs.json\n' "$BLOB" | git mktree)
C=$(git commit-tree "$TREE" -m "seed live data")
git push origin "$C:refs/heads/live-data"
```

(b) Switch Pages to workflow deploys (merge the PR with publish.yml first):

```bash
gh api -X PUT repos/A9885/job-feed-starter/pages -f build_type=workflow
```

(c) MANDATORY: restrict the `github-pages` environment to main (Settings > Environments > github-pages > Deployment branches: Selected branches = main), or via API:

```bash
gh api -X PUT repos/A9885/job-feed-starter/environments/github-pages \
  -F 'deployment_branch_policy[protected_branches]=false' -F 'deployment_branch_policy[custom_branch_policies]=true'
gh api -X POST repos/A9885/job-feed-starter/environments/github-pages/deployment-branch-policies -f name=main
```

(d) Render dashboard: Settings > Build & Deploy > Auto-Deploy: "After CI Checks Pass". (render.yaml is documentation only; the service was created manually.)

(e) First run and checks:

```bash
gh workflow run publish.yml && gh run watch
gh run list --workflow=publish.yml --event schedule        # must show a success before trusting the cron
curl -s "https://a9885.github.io/job-feed-starter/live_jobs.json?cb=$(date +%s)" | tee /tmp/p.json | shasum -a 256
python3 -c 'import json;print(json.load(open("/tmp/p.json"))["generated_at"])'
python scripts/validate_snapshot.py /tmp/p.json
python scripts/verify_render.py --url https://job-feed-starter-9tyq.onrender.com --commit "$(git rev-parse origin/main)"
python scripts/compare_api.py --spawn-local --remote-url https://job-feed-starter-9tyq.onrender.com
python scripts/compare_api.py --spawn-local --local-only   # local counts + sha only
```

Expected `scripts/compare_api.py` result and `/version` match only after the merge deploys. The workflow's own `verify` job performs the Pages sha256 + generated_at comparison and fails if they differ.

## Rollback

- Bad data: `gh workflow run publish.yml` after fixing, or restore an earlier snapshot by force-pushing a commit with the good file to `live-data` and re-running publish (live-data has no history, so keep a copy of a known-good file; the Pages artifact of an earlier run can also be redeployed by re-running that run).
- Bad code: `git revert <sha>` on main, push; publish.yml redeploys Pages and Render; `verify-render.yml` (or `scripts/verify_render.py`) confirms the commit.
- Stop the cron: Actions tab > publish > Disable workflow (push triggers stop too).
- Back to legacy Pages (docs/ on main; live_jobs.json then comes from the committed seed):

```bash
gh api -X PUT repos/A9885/job-feed-starter/pages -f build_type=legacy -f 'source[branch]=main' -f 'source[path]=/docs'
```

- Render: dashboard > Events > Rollback to a previous deploy.

## Not verified locally

Workflows cannot run locally (YAML parses, pytest passes; no actionlint available). Real behaviour of cron, deploy-pages, the environment rules, force-with-lease on live-data, and Render's `/version` and "After CI Checks Pass" is unverified until the first real run.

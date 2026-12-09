# External scheduler fallback (cron-job.org) — NOT ACTIVE until you set it up

Why: GitHub-native cron has not fired for `publish` / `verify-render` (see docs/DEPLOY.md). This calls GitHub's own
`workflow_dispatch` API on a clock you control. It changes nothing in the app; the workflows, `concurrency: pages`, the strict
snapshot validator and last-known-good recovery run exactly as before.

## 1. Create the token (you, in GitHub; never paste it into chat or commit it)
Settings > Developer settings > Personal access tokens > **Fine-grained tokens** > Generate new token
- Resource owner: A9885 · Repository access: **Only select repositories** > `A9885/job-feed-starter`
- Repository permissions: **Actions: Read and write** (Metadata: Read is added automatically). Nothing else.
- Expiration: 90 days (GitHub's maximum is 1 year; shorter limits the damage of a leak).
- Copy the token once; keep it only in cron-job.org (step 2) and your password manager.

## 2. Create two cron jobs at cron-job.org (free account; unlimited jobs, 1-minute minimum interval; verify limits in its UI)
Common to both: Request method **POST**; Advanced > Headers (custom headers are supported; User-Agent/Connection are not settable and are not needed):
```
Authorization: Bearer <YOUR_TOKEN>
Accept: application/vnd.github+json
X-GitHub-Api-Version: 2022-11-28
Content-Type: application/json
```
Request body: `{"ref":"main","inputs":{"trigger":"external"}}` · Success = HTTP **204** (GitHub's reply to a dispatch; set "treat 204 as success" / expected status if offered).

| Job | URL | Schedule |
|---|---|---|
| publish | `https://api.github.com/repos/A9885/job-feed-starter/actions/workflows/publish.yml/dispatches` | every 30 min, at minutes 12 and 42 (offset from GitHub's own 7/37) |
| verify-render | `https://api.github.com/repos/A9885/job-feed-starter/actions/workflows/verify-render.yml/dispatches` | hourly at minute 47 |

Enable cron-job.org failure notifications (email) so a revoked/expired token is noticed.

## 3. No duplicate work if GitHub cron also fires
- Runs share `concurrency: pages` (one at a time). Native `schedule` runs and `trigger=external` dispatches also pass `--min-age-min 20` to
  `scripts/snapshot_gate.py`: if the published snapshot already validates and is younger than 20 min, the refresh is skipped and the
  current data is simply re-deployed. A **manual** dispatch (trigger=manual, the default) always refreshes.
- Invalid or missing snapshot -> always refresh. A failed refresh still blocks deploy, so the previous site stays.

## 4. How to tell who started a run
`gh run list --workflow publish.yml --json event,displayTitle,createdAt` — titles read:
`publish (schedule)` = GitHub-native cron · `publish (workflow_dispatch / external)` = cron-job.org · `publish (workflow_dispatch / manual)` = a person · `publish (push)`.
Automation is only "complete" once at least one `external` run AND the following ones appear without anyone touching anything, and the public
`generated_at` advances (`curl -s https://a9885.github.io/job-feed-starter/live_jobs.json | grep generated_at`).

## 5. Token lifecycle
- Expiry: calendar a renewal 7 days before. Renew = generate a new fine-grained token (same settings), replace the Authorization header in both
  cron-job.org jobs, delete the old token. If the token expires, dispatches return 401 and cron-job.org emails you; the site keeps serving the last snapshot.
- Revoke immediately (GitHub > Settings > Developer settings > Fine-grained tokens > Revoke) if it leaks, you stop using this, or you rotate. Also disable the two jobs.
- Blast radius if leaked: Actions read/write on this one repo (could run/cancel workflows). It cannot push code or read other repos.

## 6. Cost and limits
Free (cron-job.org free tier; GitHub Actions minutes: ~48 publish runs/day x ~2 min is well inside the free allowance for a public repo). Third-party dependency:
cron-job.org availability and its handling of your token. Both are yours to accept.

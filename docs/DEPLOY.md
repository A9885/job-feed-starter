# Deploy and operations

## Architecture

```
cron */30 / manual / push to main
        |
   publish.yml (concurrency group "pages", one at a time)
        |
   test --> refresh (schedule/manual only) --> deploy --> verify (Pages checksum)
              |  python -m livefeed                |
              |  validate_snapshot                 +--> GitHub Pages (artifact, not a branch)
              v
   branch live-data (orphan, 1 force-pushed commit, only live_jobs.json)

push to main --> Render auto-deploy --> verify-render (/version commit == $GITHUB_SHA)
```

- main is code only. docs/live_jobs.json on main is a hand-committed seed/fallback.
- Bot data commits go to `live-data` with GITHUB_TOKEN, so they trigger nothing (no Render redeploy, no CI).
- Pages is built from `docs/` with `live_jobs.json` replaced by the freshest snapshot.
- `ci.yml` covers PRs and non-main branches; `publish.yml` `test` covers main.

## Why scheduled runs may not have been seen (UNVERIFIED)

- Only one run existed (manual); `gh run list --workflow=refresh-live-jobs.yml --event schedule` was empty when checked, and the repo was under 90 minutes old.
- GitHub cron is best-effort; new repos often see the first scheduled run delayed. Not confirmed as the cause.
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

(c) Optional: restrict the `github-pages` environment to main:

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

The workflow's own `verify` job performs the Pages sha256 + generated_at comparison and fails if they differ.

## Rollback

- Bad data: `gh workflow run publish.yml` after fixing, or restore an earlier snapshot by force-pushing a commit with the good file to `live-data` and re-running publish (live-data has no history, so keep a copy of a known-good file; the Pages artifact of an earlier run can also be redeployed by re-running that run).
- Bad code: `git revert <sha>` on main, push; publish.yml redeploys Pages and Render, and `verify-render` confirms the commit.
- Stop the cron: Actions tab > publish > Disable workflow (push triggers stop too).
- Back to legacy Pages (docs/ on main; live_jobs.json then comes from the committed seed):

```bash
gh api -X PUT repos/A9885/job-feed-starter/pages -f build_type=legacy -f 'source[branch]=main' -f 'source[path]=/docs'
```

- Render: dashboard > Events > Rollback to a previous deploy.

## Not verified locally

Workflows cannot run locally (YAML parses, pytest passes; no actionlint available). Real behaviour of cron, deploy-pages, the environment rules, force-with-lease on live-data, and Render's `/version` and "After CI Checks Pass" is unverified until the first real run.

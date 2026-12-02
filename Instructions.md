Rules for humans and agents: [AGENTS.md](AGENTS.md). Cross-zone changes: [STATE.md](STATE.md).

## Setup (once after cloning)
```bash
git config team.member <your-github-login>   # same login as in .github/CODEOWNERS
python3 --version                            # 3.9+ is needed for the hooks
```
- Claude Code picks up `CLAUDE.md` and the hooks in `.claude/settings.json` automatically (it asks you to trust the project on first run).
- Codex reads `AGENTS.md` and runs the same hooks from `.codex/hooks.json` once you trust the project and approve them in `/hooks` (again after every change to that file).
- Other agents (Cursor, …) read `AGENTS.md` but get no hooks. CI catches the same things on the PR.
- Add a `check.sh` to your zone (fast lint + tests). The hooks and CI run it.

## What the hooks do
| Where | When | What |
|---|---|---|
| Claude, Codex | file edit | file outside your zone → Claude asks the human to confirm; Codex can't ask, so it's blocked |
| Claude, Codex | `git commit` | reminds the agent to update HANDOFF.md / STATE.md |
| Claude, Codex | `gh pr create` | requires the filled-in PR template and runs the PR gate; on errors, blocks the PR |
| Claude, Codex | end of turn | `check.sh` of changed zones; red → the agent keeps fixing |
| Claude, Codex | session start, then every 10 min | board: GitHub issues for your zones (`team.py post` / `board`); at start all open ones, then only new or updated; closes messages idle for 3 h |
| CI | every PR | PR gate: `check.sh` of changed zones, "contracts/ → STATE.md", warnings about other zones |
| CI | `gate` passed / PR approved | `pr-merger` agent (Sonnet, high effort) squash-merges a PR into `dev` or comments what blocks it; a PR into `main` only from `dev`, as a merge commit |

## Branches and releases
- `dev` is the integration branch: feature branches start from it and PR back into it with `-B dev`, and the bot merges them. GitHub's default branch is `main`, so a PR without `-B` would target it; the hook blocks that.
- `main` is production. Release = a PR `dev` → `main` (`gh pr create -B main -H dev`); the bot merges it with a merge commit (not squash, so `dev` and `main` don't diverge) and refuses PRs into `main` from any other branch. Then tag it: `git tag v0.1 origin/main && git push origin v0.1`.

## Deploy (Cloud Run)
Every merge into `main` (a release) builds and deploys every service in [contracts/services.json](contracts/services.json) to Cloud Run (`.github/workflows/deploy.yml`). Re-run it by hand: Actions → deploy → Run workflow (on `main` only: GCP trusts no other branch, so unreviewed code can't reach production or the secrets).

A service is a folder with a `Dockerfile`. Rules that keep it deployable (and portable to Kubernetes later):
- listen on `$PORT` (Cloud Run sets it, default 8080);
- read secrets and other services' addresses from env vars, never hardcode them;
- keep no state on local disk: use a managed DB or bucket.

Add a service: an entry in `contracts/services.json` plus a line in your `STATE.md` section, in the same PR.
```json
{"services": {
  "backend": {
    "path": "backend",
    "secrets": ["ANTHROPIC_API_KEY"],
    "env": {"LOG_LEVEL": "info"},
    "flags": ["--memory=1Gi", "--min-instances=1"]
  }
}}
```
- `path`: folder with the Dockerfile. The key is the service name (lowercase, digits, `-`).
- Every service gets `<NAME>_URL` of every service (`BACKEND_URL`, `ML_WORKER_URL`, …). All services are public HTTPS.
- `secrets`: Secret Manager secrets, injected as env vars of the same name. Add or change one (owner of the GCP project):
  `printf %s "$VALUE" | gcloud secrets create ANTHROPIC_API_KEY --data-file=-` (new) or `gcloud secrets versions add ANTHROPIC_API_KEY --data-file=-` (new value; takes effect on the next deploy).
- `flags`: extra `gcloud run deploy` flags (memory, CPU, `--min-instances=1` against cold starts on demo day, `--timeout`, GPU).
- Check what will run: `DRY_RUN=1 GCP_PROJECT=p GCP_PROJECT_NUMBER=1 GCP_REGION=r RUN_SA=s TAG=t python3 scripts/deploy.py`.

Where to look (project `project-8cb8c088-cf78-4a99-825`): [Cloud Run](https://console.cloud.google.com/run?project=project-8cb8c088-cf78-4a99-825) for services, metrics, logs and rollback (Revisions tab); [Artifact Registry](https://console.cloud.google.com/artifacts/docker/project-8cb8c088-cf78-4a99-825/europe-central2/bhl?project=project-8cb8c088-cf78-4a99-825) for images; [Secret Manager](https://console.cloud.google.com/security/secret-manager?project=project-8cb8c088-cf78-4a99-825). Don't change env vars or secrets in the console: the next deploy overwrites them from `contracts/services.json`. Don't connect the repo in the Cloud Run console either: it would add a second deploy path.

One-time setup (repo infra owner): create a GCP project with billing, then `scripts/setup-gcp.sh <project-id> [region]`. It enables the APIs, creates the Artifact Registry repo, the runtime and deploy service accounts and Workload Identity Federation for this repo (no JSON keys), and sets the GitHub variables the workflow reads. If it fails right after creating a service account (IAM takes a few seconds to catch up), run it again.

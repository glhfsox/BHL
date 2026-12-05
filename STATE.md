# STATE

Cross-zone changes: only what other teammates' agents need to know. Rules are in AGENTS.md, section "STATE.md". Write only in your own section, newest on top, delete what's superseded.

Format: `- DD-MM HH:MM · **what** — what changed for others. Affects: zones. Where: path.`

## glhfsox — ai, data
- 04-12 18:22 · **Staging + Cloud Run deploy** — every merge into `main` deploys production; staging (all services from `dev` as `<name>-stg`) deploys only on demand: a PR into `dev` labelled `stg`, or `gh workflow run deploy.yml --ref dev`. `<NAME>_URL` always points at the same stage. Release = push the staging-tested sha to `release`, PR release → main with `Tested on staging: <sha>`. A secret that points at state (DB, bucket) needs a staging copy via `stg_secrets`. A service listens on `$PORT`, reads secrets and URLs from env, keeps no local state; list callees before callers. Affects: ai, data, backend, frontend. Where: contracts/services.json, Instructions.md#branches-and-releases.

## spdsslg — data

## SviatoslavShpylovyi — backend
- 05-12 11:31 · **Auto staging on dev** — every merge into `dev` now deploys staging (`<name>-stg`) automatically; no `stg` label, no `release` branch. Release = `gh pr create -B main -H dev`; the bot merges it once staging deployed its head, then production deploys. Supersedes the staging/release part of glhfsox's 04-12 entry. Affects: ai, data, backend, frontend. Where: .github/workflows/deploy.yml, Instructions.md#branches-and-releases.

## oshuptar — backend, frontend, presentation

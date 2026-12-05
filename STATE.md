# STATE

Cross-zone changes: only what other teammates' agents need to know. Rules are in AGENTS.md, section "STATE.md". Write only in your own section, newest on top, delete what's superseded.

Format: `- DD-MM HH:MM · **what** — what changed for others. Affects: zones. Where: path.`

## glhfsox — ai, data
- 05-12 11:55 · **Staging + Cloud Run deploy** — every merge into `main` deploys production; staging (all services from `dev` as `<name>-stg`) deploys only on demand: a PR into `dev` labelled `stg`, or `gh workflow run deploy.yml --ref dev`. `<NAME>_URL` always points at the same stage. Release = PR dev → main (`gh pr create -B main -H dev`) with `Tested on staging: <sha>` equal to its head; no `release` branch. A secret that points at state (DB, bucket) needs a staging copy via `stg_secrets`. A service listens on `$PORT`, reads secrets and URLs from env, keeps no local state; list callees before callers. Affects: ai, data, backend, frontend. Where: contracts/services.json, Instructions.md#branches-and-releases.

## spdsslg — data

## SviatoslavShpylovyi — backend

## oshuptar — backend, frontend, presentation

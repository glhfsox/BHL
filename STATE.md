# STATE

Cross-zone changes: only what other teammates' agents need to know. Rules are in AGENTS.md, section "STATE.md". Write only in your own section, newest on top, delete what's superseded.

Format: `- DD-MM HH:MM · **what** — what changed for others. Affects: zones. Where: path.`

## glhfsox — ai, data
- 01-12 23:56 · **hello smoke service** — `hello/` deployed as `hello` to check the pipeline (GET / shows whether secrets and `<NAME>_URL` arrive); every service now also gets `HELLO_URL`. Affects: none to act on. Where: hello/, contracts/services.json.
- 01-12 23:41 · **Cloud Run deploy** — services listed in `contracts/services.json` deploy on every merge to `main`; a service listens on `$PORT`, reads secrets and `<NAME>_URL` of other services from env, keeps no local state. Affects: ai, data, backend, frontend. Where: contracts/services.json, Instructions.md#deploy-cloud-run.

## spdsslg — data

## SviatoslavShpylovyi — backend

## oshuptar — backend, frontend, presentation

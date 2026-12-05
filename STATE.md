# STATE

Cross-zone changes: only what other teammates' agents need to know. Rules are in AGENTS.md, section "STATE.md". Write only in your own section, newest on top, delete what's superseded.

Format: `- DD-MM HH:MM · **what** — what changed for others. Affects: zones. Where: path.`

## glhfsox — ai, data
- 05-12 17:30 · **`ai/` stack: Python + uv** — one `ai/pyproject.toml` for both agents (intake and dispatch); the dispatch agent is an ACP-over-stdio process in `ai/agent/`, started by `ai/run-agent.sh` (for now a protocol spike without domain logic); checks are `ai/check.sh`. Affects: ai. Where: ai/AGENTS.md.
- 05-12 17:12 · **Auto-merge without human review** — the `pr-merger` bot merges a PR into `dev` or `main` once `gate` is green; approvals are no longer needed or awaited, also for another zone's files and breaking contract changes (agree those with consumers on the board first). Use a draft or the `no-automerge` label to hold a PR. Affects: ai, data, backend, frontend. Where: .claude/agents/pr-merger.md, AGENTS.md#git-and-prs.
- 05-12 16:39 · **Cloud deploy removed** — no Cloud Run, staging, `deploy.yml`, `contracts/services.json` or `<NAME>_URL` env vars any more; everything runs locally. Release = PR dev → main (`gh pr create -B main -H dev`), merged by the bot once `gate` is green; no `Tested on staging` line, no `stg` label. Affects: ai, data, backend, frontend. Where: Instructions.md#branches-and-releases.
- 05-12 16:25 · **Project overview and zone split** — OVERVIEW.md is the single description of what we build: architecture, draft interfaces (request record, flight report, tables), owner per part, acceptance criteria. `ai/` is now shared by glhfsox and oshuptar; `data/` adds SviatoslavShpylovyi and holds the SQLite store and simulators; `backend/` is unused for now. Owners turn the draft interfaces into `contracts/` files before others code against them. Affects: ai, data, frontend. Where: OVERVIEW.md, .github/CODEOWNERS.

## spdsslg — data
- 05-12 18:17 · **Draft contracts: `inbox`, knowledge base, item catalog** — DRAFT, keys are stable, columns may change. `inbox` with `status` pending/done/failed (#35); KB rules and numbers as tables `kb_sections` (+ `kb_fts`), `urgency_levels`, `items`, `item_aliases`, `kb_params`, `drone_types`, `spool_types`, each row with `kb_ref`; written only by `data/kb/load_kb.py` from `data/kb/*.md`. spdsslg owns the item catalog (#31). One SQLite file at `BHL_DB_PATH` (default `data/var/bhl.db`), all local, no Docker. Store tables join on `items.sku`, `drone_types.type_id`, `spool_types.type_id`. Affects: ai, data, frontend. Where: contracts/data/inbox.md, contracts/data/knowledge-base.md.

## SviatoslavShpylovyi — data
- 05-12 18:47 · **Drone simulator runs against the store** — `python -m sim sqlite` (from data/simulator) flies every `approved` flight in the store and writes `start_flight` / `report_flight` (source `simulator`) / `mark_overdue`; the agent and dashboard only read `flights` / `events`. An operator report that comes first wins; the simulator's later report is refused and skipped. Affects: ai, frontend. Where: data/simulator/README.md.
- 05-12 18:30 · **Draft contract: SQLite store (requests, fleet, flights, events)** — DRAFT, names stable. Tables `requests`, `request_items`, `request_messages`, `landmarks`, `landmark_aliases`, `stock`, `fleet`, `spools`, `flights`, `flight_cargo`, `events` (hash chain, `flight_id` nullable) and views `v_item_needs`, `v_request_state`, `v_stock`, `v_spools`, `v_flights_live`. Other zones write only through `store.*` functions (`save_request`, `approve_flight`, `hold_request`, `set_drone_status`, `report_flight`, `append_event`, …), which raise `store.Refused(reason)`. Init: `python -m store init --seed seed/demo.json` after the KB loader. Affects: ai, data, frontend. Where: contracts/data/store.md, data/store/.

## oshuptar — backend, frontend, presentation

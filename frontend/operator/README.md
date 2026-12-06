# Operator console (spdsslg)

A second operator UI, separate from the `frontend/` dashboard (ELEOS, SviatoslavShpylovyi), so the two can be compared. Plain React + Vite + TypeScript: no router, no CSS framework, no server yet. Design brief: [docs/design/operator-ui/README.md](../../docs/design/operator-ui/README.md). Clickable prototype: https://claude.ai/artifact/2jtwAqjiyCLNDdbGFXYyR1.

```bash
cd frontend/operator     # not the repo root: the app has its own package.json
npm ci
npm run dev              # http://localhost:5174
bash check.sh            # types + tests (vitest, jsdom)
```

## Layout

One page, top to bottom:

- **Header**: ELEOS, "Needs attention" counters (each filters the queue), live / time.
- **Map** (`src/components/MapView.tsx`): km grid, post at the centre, dashed circles of spool length (5 and 10 km), landmarks, a glyph per request (shape = state, black dot = flight overdue or lost), lines for flights in the air (dashed = overdue). Drag to move, scroll or +/− to zoom, Re-centre. A selected request is centred. Requests without a location are chips at the bottom left.
- **Details** on the right (`Details.tsx`): request, agent proposal, delivery status with flight cards, radio message, extracted fields, supplies, history. "View report" opens the flight report in the same panel (`FlightReport.tsx`).
- **Priority queue** (`Queue.tsx`): every request not closed, most urgent first (KB score, not shown), filters.
- **Messages** (`Messages.tsx`): inbox counts and the latest messages with what intake made of them.

`src/lib/queue.ts` holds the logic (order, texts, distances), covered by `src/test/queue.test.ts`. `src/lib/demo.ts` is the only data.

## Status: what is not done yet

The console reads the store through its own local API (`server/`, a Vite plugin: `GET /api/snapshot` every 3 s, `POST /api/decide`, `POST /api/edit-request`, `POST /api/recover-inbox`, `POST /api/agent` (next, outcome, release, hold, drone through `ai/run-cli.sh`; next needs `ai/.venv` and Ollama, or `DISPATCH_SCRIPT` set when starting `npm run dev`), calling `python3 -m store …` with the shared `BHL_DB_PATH`). Without a readable store it shows the demo data. Pick an item, put your login next to it in a PR, and keep this list current.

### 1. Data (blocks most of the rest)
- [x] **Decide how the browser gets the store.** Done: (a), `server/` in this folder. The app is client-only; SQLite must be read on the machine. Options: (a) a small Node server (or Vite middleware) in `frontend/operator/` using `node:sqlite` read-only, like `frontend/src/monitor/sqlite-source.ts`; (b) reuse the ELEOS server functions. Same `BHL_DB_PATH` as everyone else.
- [x] Replace `src/lib/demo.ts` with reads from the store views (`v_request_state`, `v_item_needs`, `v_flights_live`, `events`, `inbox`; [contracts/data/store.md](../../contracts/data/store.md#reading)). Do not recompute needed / delivered / in flight: take them from `v_item_needs`.
- [x] Refresh: a change in the store shows within 5 s (B1). If the file can't be read, keep the last data and mark it stale; the header now says "Live · demo data" with a fixed time.
- [ ] KB values are hard-coded: scoring (`KB` in `queue.ts`), spool lengths (`SPOOL_REACH`), loss limit (`FlightReport.tsx`), post at (0, 0), landmarks (`LANDMARKS`). Read them from `kb_params`, `urgency_levels`, `spool_types` and `landmarks`.
- [x] Proposal card text and the "all 7 checks pass" line are fixed strings: take them from the open `proposal_made` event (it carries the card text and the checks; [contracts/ai/events.md](../../contracts/ai/events.md#from-a-ui-71)).

### 2. Buttons that do nothing yet
| Button | Where | Should call |
|---|---|---|
| ~~**Approve** / **Reject…**~~ | details → Agent proposal | done: `ProposalCard.tsx`, also Edit then approve (#85) |
| ~~**Delivered / Lost… / Returned**~~ | flight report | done: `POST /api/agent` outcome |
| ~~**Recover…**~~ | messages, failed rows | done: `RecoverInbox.tsx`, `POST /api/recover-inbox` |

### 3. Actions with no button yet
- [x] Edit / merge / cancel a request (#84): `RequestEdit.tsx`.
- Ask for proposals: no button on the page (removed). Proposals come from `/next` in the IDE chat or `ai/run-cli.sh next`; the open one shows on its request with Approve / Reject (`/api/agent` still accepts `next`).
- [x] Release a held request (`ai/run-cli.sh release R-08`) and Hold (#82).
- [x] Split + approve the clear part of a `needs_clarification` request (#40): `decide` with `approve` does it when the card showed `needs_clarification`.
- [x] Answer a clarification (place or quantity) from the UI (#72): Edit request (`store.edit_request`, #84).
- Drone status ready / unavailable: no drone block on the page (removed); use `/drone` or `ai/run-cli.sh drone …`.

### 4. Missing views
- [ ] Closed requests (today) are not listed; only R-11 shows on the map.
- [ ] Several requests at one spot overlap on the map: show one glyph with a count.
- [ ] Messages: only the latest few, no filter, no paging; counts are fixed numbers.
- [ ] History does not show the event hash chain check (S3) or the `kb_ref` + `kb_version` behind a score.
- [ ] Selection, filter and the open flight report are not in the URL (lost on reload).
- [ ] Rules (KB editor) tab: dropped for now.

### 5. Not decided
- Whether this console replaces ELEOS (`frontend/src`) or the two stay separate. Visual polish of `frontend/` comes later.

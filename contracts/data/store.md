# Contract: SQLite store (requests, fleet, flights, events) — DRAFT

> **Status: draft.** Owner: SviatoslavShpylovyi (`data/store/`). Table names, keys and function names are stable; columns may still be added. Answers #33, #35 (inbox status is in [inbox.md](inbox.md)), #29 (landmarks), #40 (split a request).
> Other tables in the same file: `inbox` ([inbox.md](inbox.md)); `items`, `drone_types`, `spool_types`, `kb_params`, `kb_sections` ([knowledge-base.md](knowledge-base.md)).

## Where and how to connect

One file at `BHL_DB_PATH` (default `data/var/bhl.db`, gitignored; a relative path is taken from the repo root). The `inbox` and KB tables must exist before store rows that point to them are written: run the KB loader and create `inbox` first (spdsslg's contracts). Every connection sets `journal_mode = WAL`, `busy_timeout = 5000`, `foreign_keys = ON`. The full DDL is [data/store/store/schema.sql](../../data/store/store/schema.sql).

```bash
python3 data/kb/load_kb.py                                   # KB tables first (spdsslg)
cd data/store && python3 -m store init --seed seed/demo.json # store tables + demo fleet, spools, stock, landmarks
python3 -m store verify                                      # check the event hash chain
```

From Python (stdlib only), with `data/store` on `sys.path`:

```python
import store
db = store.connect()                      # reads BHL_DB_PATH
fid = store.approve_flight(db, "R-12", "D-3", "spool-10km", {"tourniquet": 4})
```

**Write rule:** other zones change store tables only through the functions below. Reading with plain SQL is fine. Each function is one `BEGIN IMMEDIATE` transaction that changes state and appends its event. A function that will not act raises `store.Refused` with `.reason` (a tag from the tables below) and `.detail`.

## Write functions

| Function | Who calls it | Does | Event | Refusals (`reason`) |
|---|---|---|---|---|
| `save_request(db, request, inbox_id=None)` → `"created"`/`"updated"` | intake | inserts a request, or on update changes only the keys present (`items` or `unclear_items`, when present, replaces that whole list; `unclear_items` = `[{sku, quote, question}]`, items named without a quantity); links the inbox row and sets it `done` in the same transaction. The event payload holds the request as saved: `{inbox_id, request: {...fields, items}}` | `request_created` / `request_updated` | `bad_quantity`, `item_twice` (a sku in both lists); FK error (`sqlite3.IntegrityError`) on unknown `sku` or `inbox_id`; nothing is written |
| `hold_request(db, request_id, reason)` | agent | takes a request out of the queue | `request_held` | `unknown_request`, `already_held`, `request_closed` |
| `release_request(db, request_id)` | agent | puts it back | `request_released` | `unknown_request`, `not_held` |
| `set_drone_status(db, drone_id, status, reason)` | agent | `ready` ↔ `maintenance` | `drone_ready` / `drone_unavailable` | `bad_status`, `unknown_drone`, `drone_lost`, `drone_busy` (in flight), `no_change` |
| `approve_flight(db, request_id, drone_id, spool_type_id, cargo, payload=None)` → `flight_id` | agent | D3: request open or in progress, not held, has a location; each `sku` ≤ planned need and ≤ stock on hand; drone `ready`; spool on hand. Writes the flight, its cargo, sets the drone `in_flight`. `cargo` = `{sku: qty}`, qty a positive int; `payload` (e.g. `round_id`, `attempt`) is copied into the event | `proposal_approved` | `empty_cargo`, `bad_quantity`, `unknown_request`, `request_not_open`, `request_held`, `no_location`, `over_need`, `no_stock`, `unknown_drone`, `drone_not_ready`, `no_spool` |
| `split_and_approve(db, request_id, drone_id, spool_type_id, cargo, payload=None)` → `{flight_id, new_request_id}` | agent | #40: sends the clear part of a `needs_clarification` request that has a location, at least one item with a quantity and at least one unclear item. The unclear items, `clarification`, sender, location, casualties and `received_at` go to a new `needs_clarification` request `<id>.<n>` (R-12.1) with `split_from` = the original and the same inbox links; the original becomes `open` and the flight is approved with all `approve_flight` checks. One transaction: any refusal undoes the split | `request_created` (new id), `request_split` (`{new_request_id, moved_skus}`), `proposal_approved` | `unknown_request`, `not_needs_clarification`, `request_held`, `no_location`, `no_clear_items`, `nothing_unclear`, then any `approve_flight` refusal |
| `decide(db, proposal_id, decision, reason_text="", via="ide")` → `{flight_id}` (plus `new_request_id` for a split) on approve; `{}` or `{unchanged: why}` on a rejection | agent (IDE chat), a UI through `python -m store decide` | #71: the operator's decision on an open proposal, the one place it is written. `proposal_id` is the `id` of a `proposal_made` event; the request, drone, spool, cargo and numbers are read from that event. `decision`: `approve` → `approve_flight`, or `split_and_approve` when the card showed `needs_clarification`; `skip` · `drone_unavailable` · `hold` · `other` (`reason_text` required) → the rejection, then `hold_request` / `set_drone_status(…, "maintenance")`; when that follow-up is refused the rejection stands and `unchanged` says why. `via` (`ide` or `ui`) goes into the event | `proposal_approved`; `proposal_rejected` (then `request_held` / `drone_unavailable`); `proposal_refused` when the flight is refused (the refusal is then raised) | `bad_decision`, `unknown_proposal`, `already_decided` (detail: the closing event, its side and time); every `approve_flight` / `split_and_approve` refusal |
| `start_flight(db, flight_id, expected_min, at=None)` | simulator | `approved → in_flight` | `flight_in_flight` | `unknown_flight`, `not_approved` |
| `mark_overdue(db, flight_id, at=None)` | simulator | `in_flight → overdue` (F3) | `flight_overdue` | `unknown_flight`, `not_in_flight` |
| `report_flight(db, report)` | simulator, operator | the end of a flight, OVERVIEW §5 shape. `delivered` with no `dropped` key means everything was dropped; `dropped: []` means nothing was. Drone goes `ready`, or `lost` | `flight_report` | `bad_outcome`, `bad_report` (source or qty), `unknown_flight`, `already_reported`, `over_loaded`, `dropped_not_delivered` |
| `append_event(db, type, request_id=None, flight_id=None, payload=None, at=None)` → id | everyone | any other event, e.g. `round_started`, `proposal_made`, `proposal_rejected` | as given | — |

The store does **not** check weight, battery range or fiber length: those are the agent's tool checks, shown on the card (OVERVIEW §4).

Distance is the straight line from the post (`kb_params.post_x_km/post_y_km`, else 0, 0). `cargo_kg` = Σ `items.unit_weight_kg` × qty, spool not included.

## Reading

| Read | How |
|---|---|
| New events | `store.events_after(db, cursor, types=None)` or `SELECT * FROM events WHERE id > ? ORDER BY id`; keep the last id |
| Per item amounts (D2) | `v_item_needs`: `request_id, sku, requested, delivered, in_flight, confirmed_need, planned_need` |
| Request state | `v_request_state`: `request_id, state` (`needs_clarification` · `open` · `in_progress` · `closed`), `held` (0/1), `confirmed_need`, `planned_need`, `received_at`, `updated_at` |
| Stock | `v_stock`: `sku, initial_qty, on_hand, lost` |
| Spools | `v_spools`: `spool_type_id, initial_qty, on_hand` |
| Flights | `v_flights_live`: every `flights` column plus `sender`, `drone_type`, `cargo` (JSON `{sku: {loaded, dropped}}`) |
| Proposals waiting for a decision (#71) | `store.open_proposals(db)`: the `proposal_made` events that are the newest event of their round (`payload.round_id`); the SQL is in [contracts/ai/events.md](../ai/events.md#from-a-ui-71). `store.closed_by(db, proposal_id)`: the event that closed one, or `None` while it is open |
| Rejections of a request | `SELECT payload FROM events WHERE request_id = ? AND type = 'proposal_rejected'` |
| Items waiting for a quantity (#40) | `SELECT sku, quote, question FROM request_unclear_items WHERE request_id = ?`; they never count in the views |
| Last intake change ("skip" window) | `requests.updated_at`, or the `request_updated` event |

Rules behind the views: `delivered` counts `dropped` on delivered flights; `in_flight` counts `loaded` on `approved`, `in_flight` and `overdue` flights. Stock goes down for cargo out or lost and for cargo dropped; returned cargo and the undropped part of a delivered flight come back. A spool is spent on every approved flight. MVP assumption: every drone is round-trip and every spool is spent, so `drone_types.round_trip` and `spool_types.spent` are not read yet. `in_progress` wins over `closed` while any flight is in the air.

## Recover a failed inbox message

`python -m store recover-inbox` takes one JSON object on stdin and returns one JSON object on stdout.
Run it from `data/store` using the shared `BHL_DB_PATH`. Example body:

```json
{"inboxId":42,"mode":"new","sender":"Birch-2","xKm":4.2,"yKm":6.1,"items":[{"sku":"water_l","quantity":4}]}
```

Success returns `{"requestId":"R-12"}`. New requests inherit the inbox receipt time.
Use `"mode":"repeat","requestId":"R-12"` to explicitly update an open request or one awaiting clarification. Omitted SKUs and the original request timestamp are preserved. A quantity supplied for a SKU replaces its previous quantity. A null quantity records an unclear item when there is no known quantity for that SKU.

The store checks for `failed` and saves the request, message link, `done` status and event in one transaction. `request_created` and `request_updated` events carry `source: "operator"`, and manual item quotes use the marker `entered by operator`. Refusals return `{"error":"inbox_not_failed","message":""}` or another error tag. The local dashboard POST maps a stale inbox or repeat target to HTTP 409.

## Decide a proposal from a UI

`python -m store decide` takes one JSON object on stdin and returns one JSON object on stdout (#71). Run it from `data/store` using the shared `BHL_DB_PATH`. It calls `store.decide` with `via: "ui"`; the IDE chat makes the same call with `via: "ide"`.

```json
{"proposal_id": 412, "decision": "other", "reason_text": "the road is mined"}
```

`proposal_id` is the `id` of an open `proposal_made` event ([contracts/ai/events.md](../ai/events.md#from-a-ui-71)); `decision` is `approve`, `skip`, `drone_unavailable`, `hold` or `other`; `reason_text` is required for `other`.

| Reply | When |
|---|---|
| `{"ok": true, "flight_id": "F-7"}` | approved; plus `"new_request_id": "R-12.1"` when the clear part of a `needs_clarification` request was sent |
| `{"ok": true}` | rejected |
| `{"ok": true, "unchanged": "already_held: R-12"}` | rejected, but the hold or the drone status change was refused; the rejection stands |
| `{"error": "already_decided", "message": "proposal_rejected via ide at 2026-12-05T16:10:02Z"}` | the other side decided first, or the round ended: take the card off the screen |
| `{"error": "drone_not_ready", "message": "D-1 is in_flight"}` | approved, but the flight was refused (any `approve_flight` refusal); `proposal_refused` is written and the agent proposes again |
| `{"error": "bad_decision", "message": "'fly'"}`, `{"error": "unknown_proposal", "message": "99"}`, `{"error": "bad_json"}` | the call itself is wrong; nothing is written |
| `{"error": "store_unavailable", "message": "database is locked"}` | the file was busy for more than 5 s, or is not initialised; nothing is written, try again |

Every reply above comes with exit code 0: read `error`.

## Tables

### `requests`
| Column | Type | Example | Notes |
|---|---|---|---|
| id | TEXT PK | R-12 | intake chooses |
| status | TEXT | open | `needs_clarification` · `open` (intake's verdict only) |
| sender, sender_quote | TEXT | Birch-2, "Birch-2" | `sender_quote`: the callsign as the message has it, no words around it (#80) |
| x_km, y_km | REAL NULL | 4.2, 6.1 | local grid, post at (0, 0); both or neither |
| location_source | TEXT NULL | landmark | `message` · `landmark` · `last_place` · `operator` |
| location_note | TEXT NULL | near the tree line | |
| casualties, casualties_quote | INTEGER, TEXT | 2, "two wounded" | |
| clarification | TEXT NULL | Where are you? | |
| held_at, held_reason | TEXT NULL | | via `hold_request` |
| split_from | TEXT NULL | R-12 | set on the request `split_and_approve` creates |
| received_at, updated_at | TEXT | 2026-12-05T16:02:11Z | ISO UTC |

### `request_items` — PK (request_id, sku)
| request_id | sku | requested | quote |
|---|---|---|---|
| R-12 | tourniquet | 6 | need six tourniquets |
| R-12 | water_l | 4 | four litres of water |

### `request_unclear_items` — PK (request_id, sku), #40
| request_id | sku | quote | question |
|---|---|---|---|
| R-12.1 | water_l | and some water | How much water? |

A sku is in `request_items` or here, never both.

### `request_messages` — PK (request_id, inbox_id)
| request_id | inbox_id |
|---|---|
| R-12 | 14 |
| R-12 | 17 |

### `landmarks`, `landmark_aliases` (#29)
| name | x_km | y_km | note |
|---|---|---|---|
| tree_line | 4.2 | 6.1 | north edge of the field |

| alias (lower case, PK) | name |
|---|---|
| the tree line | tree_line |
| treeline | tree_line |

Lookup: `SELECT l.* FROM landmark_aliases a JOIN landmarks l USING (name) WHERE a.alias = lower(?)`. Rows: oshuptar, through `seed/*.json` for now.

### `stock`, `spools` — starting amounts; current ones are the views
| sku | initial_qty |
|---|---|
| tourniquet | 40 |

| spool_type_id | initial_qty |
|---|---|
| spool-10km | 10 |

### `fleet`
| drone_id | type_id | status | status_reason | battery_pct |
|---|---|---|---|---|
| D-3 | fpv-fiber-10 | ready | NULL | 100 |
| D-1 | fpv-fiber-10 | lost | fiber_break | 100 |

`status`: `ready` · `in_flight` · `lost` · `maintenance`.

### `flights`
| Column | Example | Written by |
|---|---|---|
| flight_id | F-7 | `approve_flight` |
| request_id, drone_id, spool_type_id | R-12, D-3, spool-10km | `approve_flight` |
| dest_x_km, dest_y_km, distance_km, cargo_kg | 4.2, 6.1, 7.406, 2.32 | `approve_flight` |
| status | in_flight | `approved` → `in_flight` → `overdue`? → `delivered` · `lost` · `returned` |
| approved_at, departed_at, expected_min | | approve, `start_flight` |
| ended_at, outcome, cause, at_km, report_source | 2026-12-05T16:19:40Z, lost, fiber_break, 6.1, simulator | `report_flight` |

### `flight_cargo` — PK (flight_id, sku)
| flight_id | sku | loaded | dropped |
|---|---|---|---|
| F-7 | tourniquet | 4 | 0 |
| F-7 | water_l | 2 | 0 |
| F-6 | tourniquet | 6 | 4 |

### `events` — append-only (UPDATE and DELETE abort), hash chain
| id | type | request_id | flight_id | payload | at | prev_hash | hash |
|---|---|---|---|---|---|---|---|
| 41 | proposal_rejected | R-12 | NULL | {"attempt":1,"reason_tag":"skip","reason_text":""} | 2026-12-05T16:10:02Z | 9f2c… | 3b7a… |
| 42 | proposal_approved | R-12 | F-7 | {"attempt":2,"drone_id":"D-3","items":{"tourniquet":4,"water_l":2},…} | 2026-12-05T16:12:03Z | 3b7a… | a71e… |
| 43 | flight_report | R-12 | F-7 | {"outcome":"lost","cause":"fiber_break","at_km":6.1,…} | 2026-12-05T16:19:40Z | a71e… | c004… |

`hash = sha256(json [prev_hash, type, request_id, flight_id, payload, at])`; the first `prev_hash` is 64 zeros. At most one `flight_report` per flight (unique index).

## Open points
1. `processing` state for inbox (#35): not added; one intake process.
2. Rule version in score events (knowledge-base.md open point 3): the agent can put it in its event payloads; no column needed.
3. Landmark rows: seed JSON for now; a loader if oshuptar prefers markdown.

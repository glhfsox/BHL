# Contract: `inbox` (raw messages) — DRAFT

> **Status: draft, not final.** Owner: spdsslg (`data/`). Columns may still change; what was settled is listed at the end.
> The store schema (requests, stock, fleet, flights, events) is SviatoslavShpylovyi's and lives in [store.md](store.md).
> The knowledge base and item catalog are in [knowledge-base.md](knowledge-base.md).

## Where

One SQLite file shared by all processes (OVERVIEW.md §4): path from env var `BHL_DB_PATH`, default `data/var/bhl.db` (gitignored). Everything runs locally, no Docker. Every connection sets:

```sql
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;
```

Writes use `BEGIN IMMEDIATE` and keep transactions short.

## Who writes, who reads

| Who | Does |
|---|---|
| Message generator (spdsslg) | inserts rows with `status = 'pending'`: `python3 data/generator/gen.py live` or `burst N` ([labelled-messages.md](labelled-messages.md)) |
| Voice input (later) | inserts rows the same way |
| Intake processor (oshuptar) | reads `pending` rows in `id` order, a row that already used model time after the rows not tried yet; sets `done` in the **same transaction** that writes the request (#35); on failure increments `attempts` and stores `error` |
| Operator console (ELEOS, `frontend/`) | reads and sends operator recovery of failed rows through the store |

## Table

```sql
CREATE TABLE inbox (
  id           INTEGER PRIMARY KEY,           -- message number, increasing
  text         TEXT    NOT NULL,              -- the radio message as heard
  kind         TEXT CHECK (kind IN ('clear', 'noisy', 'incomplete', 'repeat')),
                                              -- generator label, for the dashboard and evaluation only.
                                              -- Intake must NOT read it. NULL for real input.
  received_at  TEXT    NOT NULL,              -- ISO-8601 UTC, e.g. 2026-12-05T16:02:11Z
  status       TEXT    NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'done', 'failed')),
  attempts     INTEGER NOT NULL DEFAULT 0,    -- intake tries so far
  error        TEXT,                          -- last intake error, NULL if none
  processed_at TEXT                           -- set together with status = 'done' or 'failed'
);
CREATE INDEX inbox_status ON inbox (status, id);
```

Status flow: `pending → done`, or `pending → failed` after the intake gives up. When Ollama is down the row stays `pending` and is retried (#35); once Ollama has refused for `INTAKE_MAX_WAIT_S` (default 90 s), every pending row becomes `failed`, for manual entry (`ai/intake/loop.py`).

Operator recovery (#55) uses the [store recovery command](store.md#recover-a-failed-inbox-message).
It changes `failed → done` in the same transaction as the request write and keeps the original text, attempts, and intake error.

## Example rows

| id | text | kind | received_at | status | attempts | error | processed_at |
|---|---|---|---|---|---|---|---|---|
| 14 | Base, this is Birch-2, two wounded, need six tourniquets and four litres of water, near the tree line | clear | 2026-12-05T16:02:11Z | done | 1 | NULL | 2026-12-05T16:02:14Z |
| 15 | ...Oak-1...need...ammo...over | noisy | 2026-12-05T16:03:40Z | pending | 0 | NULL | NULL |
| 16 | Birch-2 again, need bandages | incomplete | 2026-12-05T16:04:02Z | pending | 2 | ollama timeout | NULL |

## Typical queries

```sql
-- intake: next message to process
SELECT id, text, received_at FROM inbox WHERE status = 'pending' ORDER BY id LIMIT 1;

-- generator: add a message
INSERT INTO inbox (text, kind, received_at) VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'));
```

## Settled

- No `sender` column (#46): the sender is extracted by intake from `text` and stored as `requests.sender` + `sender_quote` ([store.md](store.md)). A channel-level sender can come back with voice or a radio relay.
- Also settled: no `processing` state while one intake process runs (#35); the link to requests is the store's `request_messages(request_id, inbox_id)` ([store.md](store.md)).

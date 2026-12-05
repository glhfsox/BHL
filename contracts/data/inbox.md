# Contract: `inbox` (raw messages) — DRAFT

> **Status: draft, not final.** Owner: spdsslg (`data/`). Columns may still change; open points are listed at the end.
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
| Message generator (spdsslg) | inserts rows with `status = 'pending'` |
| Voice input (later) | inserts rows the same way |
| Intake processor (oshuptar) | reads `pending` rows in `id` order; sets `done` in the **same transaction** that writes the request (#35); on failure increments `attempts` and stores `error` |
| Dashboard (spdsslg) | reads |

## Table

```sql
CREATE TABLE inbox (
  id           INTEGER PRIMARY KEY,           -- message number, increasing
  text         TEXT    NOT NULL,              -- the radio message as heard
  sender       TEXT,                          -- call sign if the channel itself knows it (e.g. a relay); NULL from
                                              -- the generator. Under review, see open points. The sender used by the
                                              -- system is requests.sender, extracted by intake from `text` with a quote.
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

Status flow: `pending → done`, or `pending → failed` after the intake gives up. When Ollama is down the row stays `pending` and is retried (#35).

## Example rows

| id | text | sender | kind | received_at | status | attempts | error | processed_at |
|---|---|---|---|---|---|---|---|---|
| 14 | Base, this is Birch-2, two wounded, need six tourniquets and four litres of water, near the tree line | NULL | clear | 2026-12-05T16:02:11Z | done | 1 | NULL | 2026-12-05T16:02:14Z |
| 15 | ...Oak-1...need...ammo...over | NULL | noisy | 2026-12-05T16:03:40Z | pending | 0 | NULL | NULL |
| 16 | Birch-2 again, need bandages | NULL | incomplete | 2026-12-05T16:04:02Z | pending | 2 | ollama timeout | NULL |

## Typical queries

```sql
-- intake: next message to process
SELECT id, text, sender, received_at FROM inbox WHERE status = 'pending' ORDER BY id LIMIT 1;

-- generator: add a message
INSERT INTO inbox (text, kind, received_at) VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'));
```

## Open points

1. **`sender` column:** kept for now. In the MVP the generator writes only text, so it stays NULL; the system's sender is `requests.sender` (with `sender_quote`), extracted by intake. Intake (oshuptar) to say whether it has a use for it; otherwise it is dropped.

Settled: no `processing` state while one intake process runs (#35); the link to requests is the store's `request_messages(request_id, inbox_id)` ([store.md](store.md)).

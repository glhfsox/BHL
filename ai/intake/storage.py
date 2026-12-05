"""Intake's access to the shared SQLite file: `inbox` (contracts/data/inbox.md) and the store (contracts/data/store.md).

Writes to store tables go only through `store.save_request`, which also sets the inbox row `done` in the same
transaction, so a crash never leaves a `done` row without its request. Intake writes `inbox` itself only to record a
failure or a try that must be repeated.
"""

import sqlite3
from datetime import UTC, datetime

import store


def connect(path=None) -> sqlite3.Connection:
    """The shared file at `BHL_DB_PATH`, with the settings every process uses (WAL, busy timeout, foreign keys)."""
    return store.connect(path)


def pending(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Rows waiting for intake, oldest first."""
    return db.execute("SELECT id, text, received_at FROM inbox WHERE status = 'pending' ORDER BY id").fetchall()


def load_aliases(db: sqlite3.Connection) -> dict[str, str]:
    """Lower-case alias → sku, from the knowledge base (contracts/data/knowledge-base.md#item_aliases)."""
    return {r["alias"]: r["sku"] for r in db.execute("SELECT alias, sku FROM item_aliases")}


def next_request_id(db: sqlite3.Connection) -> str:
    """R-<n>, one more than the highest base id. Split ids (R-12.1) do not count. Only intake creates base ids."""
    row = db.execute(
        "SELECT MAX(CAST(substr(id, 3) AS INTEGER)) FROM requests WHERE id LIKE 'R-%' AND id NOT LIKE '%.%'"
    ).fetchone()
    return f"R-{(row[0] or 0) + 1}"


def save(db: sqlite3.Connection, row: sqlite3.Row, request: dict) -> str:
    """Write a new request from this inbox row and set the row `done`, in one transaction. Returns the request id."""
    with store.tx(db):  # BEGIN IMMEDIATE: the id is chosen under the write lock
        rid = next_request_id(db)
        store.save_request(db, {**request, "id": rid, "received_at": row["received_at"]}, inbox_id=row["id"])
    return rid


def mark_failed(db: sqlite3.Connection, inbox_id: int, error: str) -> None:
    """Intake gave up on this message: the operator enters it by hand."""
    _record(db, inbox_id, error, "failed")


def note_retry(db: sqlite3.Connection, inbox_id: int, error: str) -> None:
    """A try that did not finish (Ollama down, file busy): the row stays `pending` and is tried again."""
    _record(db, inbox_id, error, "pending")


def _record(db: sqlite3.Connection, inbox_id: int, error: str, status: str) -> None:
    with store.tx(db):
        db.execute(
            "UPDATE inbox SET attempts = attempts + 1, error = ?, status = ?, "
            "processed_at = CASE WHEN ? = 'failed' THEN ? END WHERE id = ? AND status = 'pending'",
            (error, status, status, _now(), inbox_id),
        )


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

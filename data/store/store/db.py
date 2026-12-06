"""Connection, schema and the event log with its hash chain (D1, D4)."""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = REPO_ROOT / "data" / "var" / "bhl.db"
GENESIS = "0" * 64


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path=None):
    """Open the shared file with the settings every process must use."""
    path = Path(path or os.environ.get("BHL_DB_PATH") or DEFAULT_PATH)
    if str(path) != ":memory:":
        if not path.is_absolute():
            path = REPO_ROOT / path  # relative paths mean the same file from any folder
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)  # autocommit; tx() opens transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    # Columns added after a file was created: CREATE TABLE IF NOT EXISTS skips them.
    # Added before the views are rebuilt, so a view never names a column that is missing.
    have = {r["name"] for r in conn.execute("PRAGMA table_info(requests)")}
    if have:
        for column, ddl in (("split_from", "TEXT REFERENCES requests(id)"), ("cancelled_at", "TEXT"),
                            ("cancelled_reason", "TEXT"), ("merged_into", "TEXT REFERENCES requests(id)")):
            if column not in have:
                conn.execute(f"ALTER TABLE requests ADD COLUMN {column} {ddl}")
    conn.execute("DROP VIEW IF EXISTS v_request_state")  # CREATE VIEW IF NOT EXISTS would keep an old definition
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))


@contextmanager
def tx(conn):
    """BEGIN IMMEDIATE ... COMMIT; nested calls join the outer transaction."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:  # SQLite may have rolled back already
            conn.execute("ROLLBACK")
        raise


def _hash(prev_hash, type, request_id, flight_id, payload, at):
    body = json.dumps([prev_hash, type, request_id, flight_id, payload, at], separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def append_event(conn, type, request_id=None, flight_id=None, payload=None, at=None):
    """The only way into `events`. Returns the new event id."""
    payload = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"))
    at = at or now()
    with tx(conn):
        row = conn.execute("SELECT hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else GENESIS
        h = _hash(prev, type, request_id, flight_id, payload, at)
        cur = conn.execute(
            "INSERT INTO events (type, request_id, flight_id, payload, at, prev_hash, hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (type, request_id, flight_id, payload, at, prev, h),
        )
        return cur.lastrowid


def verify_chain(conn):
    """Return the id of the first broken event, or None if the chain holds."""
    prev = GENESIS
    for e in conn.execute("SELECT * FROM events ORDER BY id"):
        if e["prev_hash"] != prev or e["hash"] != _hash(prev, e["type"], e["request_id"], e["flight_id"], e["payload"], e["at"]):
            return e["id"]
        prev = e["hash"]
    return None


def events_after(conn, cursor, types=None):
    """Events with id > cursor, oldest first. Readers keep the last id they saw."""
    sql, args = "SELECT * FROM events WHERE id > ?", [cursor]
    if types:
        sql += f" AND type IN ({','.join('?' * len(types))})"
        args += list(types)
    return conn.execute(sql + " ORDER BY id", args).fetchall()

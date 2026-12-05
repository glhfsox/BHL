"""Intake's access to the shared SQLite file: `inbox` (contracts/data/inbox.md) and the store (contracts/data/store.md).

Writes to store tables go only through `store.save_request`, which also sets the inbox row `done` in the same
transaction, so a crash never leaves a `done` row without its request. Intake writes `inbox` itself only to record a
failure or a try that must be repeated.
"""

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import store

from intake import merge


def connect(path=None) -> sqlite3.Connection:
    """The shared file at `BHL_DB_PATH`, with the settings every process uses (WAL, busy timeout, foreign keys)."""
    return store.connect(path)


def pending(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Rows waiting for intake, oldest first."""
    return db.execute("SELECT id, text, received_at FROM inbox WHERE status = 'pending' ORDER BY id").fetchall()


def load_catalog(db: sqlite3.Connection) -> dict[str, str]:
    """sku → name, from the knowledge base (`items`): the list the model picks a sku from."""
    return {r["sku"]: r["name"] for r in db.execute("SELECT sku, name FROM items ORDER BY sku")}


def load_aliases(db: sqlite3.Connection) -> dict[str, str]:
    """Lower-case alias → sku, from the knowledge base (contracts/data/knowledge-base.md#item_aliases)."""
    return {r["alias"]: r["sku"] for r in db.execute("SELECT alias, sku FROM item_aliases")}


def load_landmarks(db: sqlite3.Connection) -> dict[str, tuple[float, float]]:
    """Lower-case alias → (x_km, y_km), from the store (contracts/data/store.md#landmarks-landmark_aliases-29).

    Each landmark's name counts as an alias too, with spaces for underscores ("water_tower" → "water tower").
    """
    rows = db.execute("SELECT a.alias, l.name, l.x_km, l.y_km FROM landmarks l "
                      "LEFT JOIN landmark_aliases a USING (name)").fetchall()
    found = {r["name"].replace("_", " ").lower(): (r["x_km"], r["y_km"]) for r in rows}
    found.update({r["alias"]: (r["x_km"], r["y_km"]) for r in rows if r["alias"]})
    return found


def post_place(db: sqlite3.Connection) -> tuple[float, float]:
    """The post on the grid: `post_x_km`, `post_y_km` from `kb_params` (contracts/data/knowledge-base.md), else (0, 0)."""
    rows = dict(db.execute("SELECT key, value_num FROM kb_params WHERE key IN ('post_x_km', 'post_y_km')").fetchall())
    return rows.get("post_x_km") or 0.0, rows.get("post_y_km") or 0.0


def callsign(sender: str) -> str:
    """"Birch-2", "birch 2" and "BIRCH2" are one sender."""
    return re.sub(r"[^a-z0-9]", "", sender.lower())


def last_place(db: sqlite3.Connection, sender: str | None, received_at: str, minutes: float) -> tuple[float, float] | None:
    """The sender's latest place that a message or the operator stated, at most `minutes` before `received_at`.

    A place that was itself taken from an older message (`last_place`) does not count: reusing it must not keep a
    stale place alive.
    """
    if not sender:
        return None
    now, who = _parse(received_at), callsign(sender)
    rows = db.execute(
        "SELECT sender, x_km, y_km, received_at FROM requests WHERE x_km IS NOT NULL "
        "AND location_source IN ('message', 'landmark', 'operator')"
    ).fetchall()
    places = [(_parse(r["received_at"]), (r["x_km"], r["y_km"])) for r in rows if callsign(r["sender"] or "") == who]
    recent = [p for p in places if now - timedelta(minutes=minutes) <= p[0] <= now]
    return max(recent)[1] if recent else None


def next_request_id(db: sqlite3.Connection) -> str:
    """R-<n>, one more than the highest base id. Split ids (R-12.1) do not count. Only intake creates base ids."""
    row = db.execute(
        "SELECT MAX(CAST(substr(id, 3) AS INTEGER)) FROM requests WHERE id LIKE 'R-%' AND id NOT LIKE '%.%'"
    ).fetchone()
    return f"R-{(row[0] or 0) + 1}"


@dataclass
class Target:
    """Where a message goes (I3). `merge_into` set: update that request. Else `repeat_of` set: a new request marked as
    a possible repeat of it. Neither: a plain new request. `flown`: skus already sent to this sender within the window.
    """
    merge_into: str | None = None
    repeat_of: tuple[str, int] | None = None  # (request id, minutes ago)
    flown: set[str] = field(default_factory=set)


def find_target(db: sqlite3.Connection, sender: str | None, received_at: str, window_min: float) -> Target:
    """The sender's request a message joins: the newest one with no flight yet whose last message is at most
    `window_min` minutes old, or, at any age, one that waits for an answer the sender can give (its place, or a quantity
    in `unclear_items`). Other questions (an unknown item, a possible repeat) wait for the operator, so their request
    keeps the window: later messages must not be trapped in it.
    A request with a flight is never changed; a message that soon after it may be a repeat. No sender, no merge.
    """
    if not sender:
        return Target()
    now, who = _parse(received_at), callsign(sender)
    rows = db.execute(
        "SELECT r.id, r.sender, r.status, MAX(r.received_at, COALESCE(MAX(i.received_at), r.received_at)) AS last_at, "
        "EXISTS (SELECT 1 FROM flights f WHERE f.request_id = r.id) AS flown, "
        "(r.x_km IS NULL OR EXISTS (SELECT 1 FROM request_unclear_items u WHERE u.request_id = r.id)) AS asks_sender "
        "FROM requests r LEFT JOIN request_messages m ON m.request_id = r.id LEFT JOIN inbox i ON i.id = m.inbox_id "
        "GROUP BY r.id"
    ).fetchall()
    window = timedelta(minutes=window_min)
    mine = sorted(((now - _parse(r["last_at"]), r) for r in rows if callsign(r["sender"] or "") == who),
                  key=lambda p: p[0])
    recent_flown = [(age, r) for age, r in mine if r["flown"] and age <= window]
    flown = {c["sku"] for _, r in recent_flown for c in db.execute(
        "SELECT sku FROM flight_cargo JOIN flights USING (flight_id) WHERE request_id = ?", (r["id"],))}
    for age, r in mine:
        answer = r["status"] == "needs_clarification" and r["asks_sender"]
        if not r["flown"] and (answer or age <= window):
            return Target(merge_into=r["id"], flown=flown)
    if recent_flown:
        age, r = recent_flown[0]
        return Target(repeat_of=(r["id"], max(0, round(age.total_seconds() / 60))), flown=flown)
    return Target()


def load_request(db: sqlite3.Connection, rid: str) -> dict:
    """A saved request with its `items` and `unclear_items`, in the shape `store.save_request` takes."""
    request = dict(db.execute("SELECT * FROM requests WHERE id = ?", (rid,)).fetchone())
    request["items"] = [dict(r) for r in db.execute(
        "SELECT sku, requested, quote FROM request_items WHERE request_id = ?", (rid,))]
    request["unclear_items"] = [dict(r) for r in db.execute(
        "SELECT sku, quote, question FROM request_unclear_items WHERE request_id = ?", (rid,))]
    return request


def save(db: sqlite3.Connection, row: sqlite3.Row, request: dict, modes: dict[str, str] | None = None,
         place_stated: bool = True, window_min: float = 10.0) -> tuple[str, str]:
    """Write the request from this inbox row and set the row `done`, in one transaction: merged into the sender's
    request (`find_target`), or new. Returns (request id, "created" · "updated").

    The target is chosen under the write lock, so a flight approved meanwhile cannot slip in between.
    """
    with store.tx(db):  # BEGIN IMMEDIATE
        target = find_target(db, request.get("sender"), row["received_at"], window_min)
        if target.merge_into:
            new = merge.drop_flown(request, target.flown, modes or {})
            merged = merge.merge(load_request(db, target.merge_into), new, modes or {}, place_stated)
            return target.merge_into, store.save_request(db, {**merged, "id": target.merge_into}, inbox_id=row["id"])
        if target.repeat_of:
            request = merge.mark_repeat(request, *target.repeat_of)
        rid = next_request_id(db)
        store.save_request(db, {**request, "id": rid, "received_at": row["received_at"]}, inbox_id=row["id"])
    return rid, "created"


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


def _parse(stamp: str) -> datetime:
    at = datetime.fromisoformat(stamp)
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

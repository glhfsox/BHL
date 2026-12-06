"""What the model reads through its tools: the queue with scores, free drones, stock, the checks of one flight.

Plain SQL on the shared SQLite file (contracts/data/store.md, knowledge-base.md); every number comes from numbers.py.
`db` is a connection from store.connect(): rows are sqlite3.Row.
"""

import json
from datetime import UTC, datetime, timedelta

from .numbers import KBError, Unusable, distance, fit_load, flight_checks, rule, score

SKIP_MINUTES = 10  # "Skip for now" hides a request this long, or until intake changes it


class _Params(dict):
    def __missing__(self, key):
        raise KBError(f"kb_params has no {key!r}")


def _params(db) -> dict:
    return _Params((row["key"], row) for row in db.execute("SELECT * FROM kb_params"))


_REQUEST = """SELECT r.id, r.sender, r.x_km, r.y_km, r.location_note, r.casualties, r.received_at, s.state, s.held,
                     (SELECT COUNT(*) FROM flights f
                       WHERE f.status = 'lost' AND f.dest_x_km = r.x_km AND f.dest_y_km = r.y_km) AS lost_flights
              FROM requests r JOIN v_request_state s ON s.request_id = r.id"""
_SKIPPED = """EXISTS (SELECT 1 FROM events e
                       WHERE e.request_id = r.id AND e.type = 'proposal_rejected'
                         AND json_extract(e.payload, '$.reason_tag') = 'skip'
                         AND e.at > ?
                         AND NOT EXISTS (SELECT 1 FROM events u  -- by id: times tie within a second
                                          WHERE u.request_id = r.id AND u.type IN ('request_updated', 'request_released', 'skip_cleared')
                                            AND u.id > e.id))"""
# The request may fly: open or in progress, or (#40) a needs_clarification one whose clear part store.split_and_approve
# can send, because it names an item without a quantity. Place, clear need and holds are checked beside this.
_FLIES = """(s.state IN ('open', 'in_progress')
             OR s.state = 'needs_clarification' AND EXISTS (SELECT 1 FROM request_unclear_items u WHERE u.request_id = r.id))"""


def _skip_start(now: datetime) -> str:
    return (now - timedelta(minutes=SKIP_MINUTES)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _row(db, r, params: dict, now: datetime) -> dict:
    items = db.execute(
        """SELECT n.sku, i.name, i.unit, i.unit_weight_kg, n.requested, n.delivered, n.in_flight,
                  n.planned_need AS still_needed, l.id, l.id AS urgency, l.points, l.kb_ref
           FROM v_item_needs n JOIN items i ON i.sku = n.sku JOIN urgency_levels l ON l.id = i.urgency_level
           WHERE n.request_id = ? ORDER BY n.sku""",
        (r["id"],),
    ).fetchall()
    received = datetime.fromisoformat(r["received_at"])
    if received.tzinfo is None:
        received = received.replace(tzinfo=UTC)  # the contracts say UTC; a missing "Z" must not empty the queue
    waiting = int((now - received).total_seconds() // 60)
    unclear = db.execute(
        """SELECT u.sku, u.quote, u.question, l.id, l.points, l.kb_ref
           FROM request_unclear_items u JOIN items i ON i.sku = u.sku JOIN urgency_levels l ON l.id = i.urgency_level
           WHERE u.request_id = ? ORDER BY u.sku""",
        (r["id"],),
    ).fetchall()
    # The level is that of what is still to send: tourniquets already in the air do not keep water on top.
    # An item named without a quantity still counts (kb/triage.md#unclear-items).
    levels = [i for i in items if i["still_needed"]] + unclear
    last_loss = db.execute(
        "SELECT flight_id, cause, at_km, drone_id, spool_type_id FROM flights"
        " WHERE status = 'lost' AND dest_x_km = ? AND dest_y_km = ? ORDER BY ended_at DESC, rowid DESC LIMIT 1",
        (r["x_km"], r["y_km"]),
    ).fetchone()
    if last_loss:
        cargo = db.execute("SELECT sku, loaded FROM flight_cargo WHERE flight_id = ? ORDER BY sku", (last_loss["flight_id"],))
        last_loss = dict(last_loss, items=dict(cargo.fetchall()))
    shown = ("sku", "name", "urgency", "points", "unit", "unit_weight_kg", "requested", "delivered", "in_flight", "still_needed")
    return {
        "request_id": r["id"],
        "sender": r["sender"],
        "state": r["state"],
        "held": bool(r["held"]),
        "x_km": r["x_km"],
        "y_km": r["y_km"],
        "location_note": r["location_note"],
        "distance_km": None if r["x_km"] is None else distance(r["x_km"], r["y_km"], params),
        "casualties": r["casualties"],
        "waiting_min": waiting,
        "score": score(levels, r["casualties"], waiting, params) if levels else None,  # None: nothing left to send
        "lost_flights": r["lost_flights"],  # to this place
        "loss_limit_reached": r["lost_flights"] >= params["loss_limit"]["value_num"],
        "last_loss": last_loss,  # {flight_id, cause, at_km, drone_id, spool_type_id, items: {sku: loaded}} of the latest one
        "items": [{key: i[key] for key in shown} for i in items],
        "unclear": [{key: u[key] for key in ("sku", "quote", "question")} for u in unclear],  # never loaded
        "inbox": [m["inbox_id"] for m in db.execute(
            "SELECT inbox_id FROM request_messages WHERE request_id = ? ORDER BY inbox_id", (r["id"],))],
    }  # fmt: skip


def queue(db, now: datetime | None = None) -> list[dict]:
    """Requests a flight can be proposed for, most urgent first: located, not held, not skipped, something to send,
    open or in progress or the clear part of a needs_clarification request (_FLIES)."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    params = _params(db)
    rule(params, "tie_break", "older_first")
    requests = db.execute(
        _REQUEST
        + f""" WHERE {_FLIES} AND NOT s.held AND s.planned_need > 0 AND r.x_km IS NOT NULL
             AND NOT {_SKIPPED}
           ORDER BY r.received_at, r.id""",
        (_skip_start(now),),
    ).fetchall()
    rows = [_row(db, r, params, now) for r in requests]
    return sorted(rows, key=lambda request: -request["score"]["total"])  # stable: equal scores stay older first


def request(db, request_id: str, now: datetime | None = None) -> dict:
    """One request as queue() shows it, also when it is not in the queue (held, skipped, nothing left to send)."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return _row(db, _one(db, _REQUEST + " WHERE r.id = ?", request_id, "request"), _params(db), now)


def skipped(db, request_id: str) -> bool:
    """Whether "Skip for now" still hides this existing request from the queue."""
    sql = f"SELECT {_SKIPPED} FROM requests r WHERE r.id = ?"
    return bool(db.execute(sql, (_skip_start(datetime.now(UTC)), request_id)).fetchone()[0])


def to_hold_for_losses(db) -> list[tuple[str, int]]:
    """(request id, flights lost to its place) for every request the loss limit should stop (OVERVIEW A5).

    Not closed, not held, its place has reached `loss_limit`, and the operator has not released it since the last loss
    there: /release is their explicit decision to try again, and a further loss needs a new one.
    """
    sql = """WITH lost AS (SELECT r.id, COUNT(*) AS n, MAX(e.id) AS last_id
                             FROM requests r JOIN v_request_state s ON s.request_id = r.id
                             JOIN flights f ON f.status = 'lost' AND f.dest_x_km = r.x_km AND f.dest_y_km = r.y_km
                             JOIN events e ON e.flight_id = f.flight_id AND e.type = 'flight_report'
                            WHERE s.state != 'closed' AND NOT s.held
                            GROUP BY r.id)
             SELECT id, n FROM lost
              WHERE n >= ? AND NOT EXISTS (SELECT 1 FROM events u WHERE u.request_id = lost.id
                                              AND u.type = 'request_released' AND u.id > lost.last_id)
              ORDER BY id"""
    return [tuple(row) for row in db.execute(sql, (_params(db)["loss_limit"]["value_num"],))]


def history(db, request_ids: list[str], last: int = 3) -> dict[str, list[dict]]:
    """What the operator wrote when rejecting proposals for these requests ("Other reason…"), newest first.

    Rejections without words are left out: a skip expires, a hold ends with /release, a drone comes back with /drone.
    """
    found = {rid: [] for rid in request_ids}
    rows = db.execute(
        f"SELECT request_id, at, payload FROM events WHERE type = 'proposal_rejected'"
        f" AND request_id IN ({','.join('?' * len(request_ids))}) ORDER BY id DESC",
        request_ids,
    )
    for row in rows:
        payload = json.loads(row["payload"])
        if payload.get("reason_text") and len(found[row["request_id"]]) < last:
            proposal = payload["proposal"]
            found[row["request_id"]].append(
                {"at": row["at"], "text": payload["reason_text"], "drone_id": proposal["drone_id"], "items": proposal["items"]}
            )
    return found


def drones(db) -> list[dict]:
    """Drones free to fly now, each with the limits of its type."""
    return [
        dict(row)
        for row in db.execute(
            "SELECT f.drone_id, t.* FROM fleet f JOIN drone_types t ON t.type_id = f.type_id"
            " WHERE f.status = 'ready' ORDER BY f.drone_id"
        )
    ]


def stock(db) -> dict:
    """What is on hand: items and fiber spools."""
    items = "SELECT s.sku, i.name, i.unit, i.unit_weight_kg, s.on_hand FROM v_stock s JOIN items i ON i.sku = s.sku"
    spools = "SELECT t.*, s.on_hand FROM v_spools s JOIN spool_types t ON t.type_id = s.spool_type_id"
    return {
        "items": [dict(row) for row in db.execute(items + " ORDER BY s.sku")],
        "spools": [dict(row) for row in db.execute(spools + " ORDER BY t.length_km")],
    }


def _one(db, sql: str, key: str, what: str):
    row = db.execute(sql, (key,)).fetchone()
    if row is None:
        raise Unusable(f"unknown {what} {key!r}")
    return row


def fit(db, request_id: str, drone_id: str) -> dict:
    """The flight code would send to this request with this drone: {request_id, drone_id, spool_type_id, items, left,
    max_cargo_kg, result}. The model copies it; it never picks a spool or counts a load itself.

    The spool is the lightest type whose flight passes every check (the most room for the load; then the shortest);
    when none passes, the lightest, with its failed checks. items is numbers.fit_load for the room that spool leaves,
    left what stays behind, result check() of the flight (None when nothing fits). Unusable: an unknown id, a request
    without a place.
    """
    wanted = request(db, request_id)
    if wanted["x_km"] is None:
        raise Unusable(f"request {request_id!r} has no location")
    drone = _one(
        db, "SELECT t.* FROM fleet f JOIN drone_types t ON t.type_id = f.type_id WHERE f.drone_id = ?", drone_id, "drone"
    )
    supplies = stock(db)
    on_hand = {i["sku"]: i["on_hand"] for i in supplies["items"]}
    items = [i for i in wanted["items"] if i["still_needed"]]
    rows = []
    for spool in sorted(supplies["spools"], key=lambda s: (s["weight_kg"], s["length_km"])):
        room = round(drone["payload_kg"] - spool["weight_kg"], 3)
        load = fit_load(items, room, on_hand)
        left = {i["sku"]: i["still_needed"] - load.get(i["sku"], 0) for i in items if i["still_needed"] > load.get(i["sku"], 0)}
        flight = {"request_id": request_id, "drone_id": drone_id, "spool_type_id": spool["type_id"], "items": load}
        rows.append({**flight, "left": left, "max_cargo_kg": room, "length_km": spool["length_km"],
                     "result": check(db, flight) if load else None})  # fmt: skip
    passing = [r for r in rows if r["result"] and all(c["ok"] for c in r["result"]["checks"])]
    loss = wanted["last_loss"]
    if loss and loss["cause"] == "fiber_break":
        # shortcut: "after a fiber break take a longer spool" is our assumption, written here; move it to the KB
        # when more loss causes get a rule
        lost = next((s["length_km"] for s in supplies["spools"] if s["type_id"] == loss["spool_type_id"]), 0)
        passing = [r for r in passing if r["length_km"] > lost] or passing
    return (passing or rows)[0]


def fits(db, queue: list, drones: list) -> dict:
    """{request id: {drone type id: fit()}} for the snapshot: each request of the queue with the first free drone of
    each type (drones of one type carry the same)."""
    first = {d["type_id"]: d["drone_id"] for d in reversed(drones)}
    return {r["request_id"]: {t: fit(db, r["request_id"], d) for t, d in first.items()} for r in queue}


def check(db, proposal: dict) -> dict:
    """Every check of one proposed flight: {request_id, drone_id, spool_type_id, items: {sku: qty}}.

    Weight, battery, fiber and stock from numbers.py, plus what the store would refuse on approval: more than the
    request still needs, a drone that is not ready, a request that is held or may not fly (_FLIES). Unusable (an id
    that does not exist, a request without a place, an empty load, a quantity that is not a whole number above zero) is
    an answer for the model, not a card for the operator.
    """
    load = proposal["items"]
    request = _one(
        db,
        f"SELECT r.id, r.x_km, r.y_km, s.state, s.held, {_FLIES} AS flies FROM requests r"
        " JOIN v_request_state s ON s.request_id = r.id WHERE r.id = ?",
        proposal["request_id"],
        "request",
    )
    if request["x_km"] is None:
        raise Unusable(f"request {request['id']!r} has no location")
    drone = _one(
        db,
        "SELECT f.status, t.* FROM fleet f JOIN drone_types t ON t.type_id = f.type_id WHERE f.drone_id = ?",
        proposal["drone_id"],
        "drone",
    )
    spool = _one(
        db,
        "SELECT t.*, COALESCE(s.on_hand, 0) AS on_hand FROM spool_types t"
        " LEFT JOIN v_spools s ON s.spool_type_id = t.type_id WHERE t.type_id = ?",
        proposal["spool_type_id"],
        "spool type",
    )
    items = {i["sku"]: i for i in db.execute(f"SELECT * FROM items WHERE sku IN ({','.join('?' * len(load))})", list(load))}
    if unknown := sorted(set(load) - set(items)):
        raise Unusable(f"unknown items {unknown}")
    on_hand = dict(db.execute("SELECT sku, on_hand FROM v_stock").fetchall())
    result = flight_checks(
        request["x_km"], request["y_km"], load, drone, spool, items, on_hand, spool["on_hand"], _params(db)
    )
    need = dict(db.execute("SELECT sku, planned_need FROM v_item_needs WHERE request_id = ?", (request["id"],)).fetchall())
    over = {sku: need.get(sku, 0) for sku, qty in load.items() if qty > need.get(sku, 0)}
    result["checks"] += [
        {"check": "need", "ok": not over, "over": over},  # over: what the request still needs of each item sent in excess
        {"check": "drone", "ok": drone["status"] == "ready", "status": drone["status"]},
        {
            "check": "request",
            "ok": bool(request["flies"]) and not request["held"],
            "state": request["state"],
            "held": bool(request["held"]),
        },
    ]
    return result

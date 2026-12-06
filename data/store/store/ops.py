"""Write functions other zones call. Each one is a single transaction that
changes state and appends its event, so state and log never disagree (D3, D4)."""
import json
import math

from .db import append_event, now, tx

DRONE_STATUSES_SET_BY_OPERATOR = ("ready", "maintenance")
OUTCOMES = ("delivered", "lost", "returned")


class Refused(Exception):
    """A write the store will not do. `reason` is a short machine tag."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


# Requests (intake) ------------------------------------------------------------

REQUEST_FIELDS = ("status", "sender", "sender_quote", "x_km", "y_km", "location_source", "location_note",
                  "casualties", "casualties_quote", "clarification", "split_from")


def save_request(conn, request, inbox_id=None, *, source=None, extra=None):
    """Create a request or update it (a repeat from the same sender, I3).

    `request`: {"id", "status", "items": [{"sku", "requested", "quote"}],
    "unclear_items": [{"sku", "quote", "question"}], ...REQUEST_FIELDS}.
    On update only the keys present are changed; "items" or "unclear_items",
    when present, replaces that whole list. When `inbox_id` is given, that inbox row is
    linked and marked done in the same transaction (#35). The event carries the
    request as saved, so /why can show the version a proposal used. `extra` keys
    (the operator's `via`, `changed`, `before`, ...) are added to that payload.
    Returns "created" or "updated"."""
    rid = request["id"]
    for i in request.get("items", []):
        if not _count(i.get("requested")):
            raise Refused("bad_quantity", f"{i.get('sku')}: {i.get('requested')!r}")
    twice = {i["sku"] for i in request.get("items", [])} & {u["sku"] for u in request.get("unclear_items", [])}
    if twice:
        raise Refused("item_twice", ", ".join(sorted(twice)))
    t = now()
    with tx(conn):
        exists = conn.execute("SELECT 1 FROM requests WHERE id = ?", (rid,)).fetchone()
        if exists:
            fields = {k: request[k] for k in REQUEST_FIELDS if k in request}
            conn.execute(f"UPDATE requests SET {''.join(f'{k} = ?, ' for k in fields)}updated_at = ? WHERE id = ?",
                         (*fields.values(), t, rid))
            if "items" in request:
                conn.execute("DELETE FROM request_items WHERE request_id = ?", (rid,))
            if "unclear_items" in request:
                conn.execute("DELETE FROM request_unclear_items WHERE request_id = ?", (rid,))
        else:
            fields = {k: request.get(k) for k in REQUEST_FIELDS}
            fields["casualties"] = fields["casualties"] or 0
            conn.execute(f"INSERT INTO requests (id, {', '.join(fields)}, received_at, updated_at) "
                         f"VALUES (?, {', '.join('?' * len(fields))}, ?, ?)",
                         (rid, *fields.values(), request.get("received_at") or t, t))
        conn.executemany("INSERT INTO request_items (request_id, sku, requested, quote) VALUES (?, ?, ?, ?)",
                         [(rid, i["sku"], i["requested"], i["quote"]) for i in request.get("items", [])])
        conn.executemany("INSERT INTO request_unclear_items (request_id, sku, quote, question) VALUES (?, ?, ?, ?)",
                         [(rid, u["sku"], u["quote"], u["question"]) for u in request.get("unclear_items", [])])
        if inbox_id is not None:
            conn.execute("INSERT OR IGNORE INTO request_messages (request_id, inbox_id) VALUES (?, ?)", (rid, inbox_id))
            conn.execute("UPDATE inbox SET status = 'done', processed_at = ? WHERE id = ?", (t, inbox_id))
        kind = "updated" if exists else "created"
        payload = {"inbox_id": inbox_id, "request": _saved_request(conn, rid)}
        if source is not None:
            payload["source"] = source
        payload.update(extra or {})
        append_event(conn, f"request_{kind}", request_id=rid, payload=payload)
    return kind


def split_and_approve(conn, request_id, drone_id, spool_type_id, cargo, payload=None):
    """#40: send the clear part of a `needs_clarification` request. The unclear
    items, the question, the sender, the location and `received_at` move to a
    new `needs_clarification` request ("R-12.1", `split_from` = R-12); R-12
    becomes `open` and the flight is approved exactly as in `approve_flight`.
    One transaction: any refusal there undoes the split too.
    Returns {"flight_id", "new_request_id"}."""
    with tx(conn):
        req = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
        if not req:
            raise Refused("unknown_request", request_id)
        if req["status"] != "needs_clarification":
            raise Refused("not_needs_clarification", request_id)
        if req["held_at"] is not None:
            raise Refused("request_held", request_id)
        if req["x_km"] is None:
            raise Refused("no_location", request_id)
        if not conn.execute("SELECT 1 FROM request_items WHERE request_id = ?", (request_id,)).fetchone():
            raise Refused("no_clear_items", request_id)
        moved = [r["sku"] for r in conn.execute(
            "SELECT sku FROM request_unclear_items WHERE request_id = ? ORDER BY sku", (request_id,))]
        if not moved:
            raise Refused("nothing_unclear", request_id)

        n = 1
        while conn.execute("SELECT 1 FROM requests WHERE id = ?", (f"{request_id}.{n}",)).fetchone():
            n += 1
        new_id, t = f"{request_id}.{n}", now()
        copied = ("sender", "sender_quote", "x_km", "y_km", "location_source", "location_note",
                  "casualties", "casualties_quote", "clarification")
        conn.execute(f"INSERT INTO requests (id, status, {', '.join(copied)}, split_from, received_at, updated_at) "
                     f"VALUES (?, 'needs_clarification', {', '.join('?' * len(copied))}, ?, ?, ?)",
                     (new_id, *(req[k] for k in copied), request_id, req["received_at"], t))
        conn.execute("UPDATE request_unclear_items SET request_id = ? WHERE request_id = ?", (new_id, request_id))
        conn.execute("INSERT INTO request_messages (request_id, inbox_id) "
                     "SELECT ?, inbox_id FROM request_messages WHERE request_id = ?", (new_id, request_id))
        conn.execute("UPDATE requests SET status = 'open', clarification = NULL, updated_at = ? WHERE id = ?",
                     (t, request_id))
        append_event(conn, "request_created", request_id=new_id,
                     payload={"inbox_id": None, "request": _saved_request(conn, new_id)})
        append_event(conn, "request_split", request_id=request_id,
                     payload={"new_request_id": new_id, "moved_skus": moved})
        flight_id = approve_flight(conn, request_id, drone_id, spool_type_id, cargo, payload)
    return {"flight_id": flight_id, "new_request_id": new_id}


def hold_request(conn, request_id, reason=""):
    with tx(conn):
        st = conn.execute("SELECT state FROM v_request_state WHERE request_id = ?", (request_id,)).fetchone()
        if st and st["state"] == "closed":
            raise Refused("request_closed", request_id)
        if conn.execute("UPDATE requests SET held_at = ?, held_reason = ? WHERE id = ? AND held_at IS NULL",
                        (now(), reason, request_id)).rowcount == 0:
            _refuse_missing(conn, "requests", "id", request_id, "already_held")
        append_event(conn, "request_held", request_id=request_id, payload={"reason": reason})


def release_request(conn, request_id):
    with tx(conn):
        if conn.execute("UPDATE requests SET held_at = NULL, held_reason = NULL WHERE id = ? AND held_at IS NOT NULL",
                        (request_id,)).rowcount == 0:
            _refuse_missing(conn, "requests", "id", request_id, "not_held")
        append_event(conn, "request_released", request_id=request_id)


# Fleet (operator) -------------------------------------------------------------

def set_drone_status(conn, drone_id, status, reason=""):
    """Operator takes a drone out (`maintenance`) or brings it back (`ready`)."""
    if status not in DRONE_STATUSES_SET_BY_OPERATOR:
        raise Refused("bad_status", f"operator sets only {DRONE_STATUSES_SET_BY_OPERATOR}")
    with tx(conn):
        row = conn.execute("SELECT status FROM fleet WHERE drone_id = ?", (drone_id,)).fetchone()
        if not row:
            raise Refused("unknown_drone", drone_id)
        if row["status"] == "lost":
            raise Refused("drone_lost", drone_id)
        if row["status"] not in DRONE_STATUSES_SET_BY_OPERATOR:
            raise Refused("drone_busy", f"{drone_id} is {row['status']}")
        if row["status"] == status:
            raise Refused("no_change", f"{drone_id} is already {status}")
        conn.execute("UPDATE fleet SET status = ?, status_reason = ? WHERE drone_id = ?", (status, reason or None, drone_id))
        append_event(conn, "drone_ready" if status == "ready" else "drone_unavailable",
                     payload={"drone_id": drone_id, "reason": reason})


# Flights ----------------------------------------------------------------------

def approve_flight(conn, request_id, drone_id, spool_type_id, cargo, payload=None):
    """D3: request open and not held, cargo within planned need and stock,
    drone ready, spool on hand; then the flight, its cargo and
    `proposal_approved`. `cargo` = {sku: qty}. Returns the flight id or raises
    Refused. Limits (weight, battery, fiber) are the agent's checks, not ours."""
    if not cargo:
        raise Refused("empty_cargo")
    bad = [s for s, q in cargo.items() if not _count(q)]
    if bad:
        raise Refused("bad_quantity", ", ".join(f"{s}: {cargo[s]!r}" for s in bad))
    with tx(conn):
        req = conn.execute("SELECT r.x_km, r.y_km, s.state, s.held FROM requests r "
                           "JOIN v_request_state s ON s.request_id = r.id WHERE r.id = ?", (request_id,)).fetchone()
        if not req:
            raise Refused("unknown_request", request_id)
        if req["state"] not in ("open", "in_progress"):
            raise Refused("request_not_open", req["state"])
        if req["held"]:
            raise Refused("request_held", request_id)
        if req["x_km"] is None:
            raise Refused("no_location", request_id)
        need = {r["sku"]: r["planned_need"] for r in
                conn.execute("SELECT sku, planned_need FROM v_item_needs WHERE request_id = ?", (request_id,))}
        for sku, qty in cargo.items():
            if qty > need.get(sku, 0):
                raise Refused("over_need", f"{sku}: {qty} > {need.get(sku, 0)}")
            on_hand = conn.execute("SELECT on_hand FROM v_stock WHERE sku = ?", (sku,)).fetchone()
            if not on_hand or on_hand["on_hand"] < qty:
                raise Refused("no_stock", f"{sku}: {qty} > {on_hand['on_hand'] if on_hand else 0}")
        drone = conn.execute("SELECT status FROM fleet WHERE drone_id = ?", (drone_id,)).fetchone()
        if not drone:
            raise Refused("unknown_drone", drone_id)
        if drone["status"] != "ready":
            raise Refused("drone_not_ready", f"{drone_id} is {drone['status']}")
        spool = conn.execute("SELECT on_hand FROM v_spools WHERE spool_type_id = ?", (spool_type_id,)).fetchone()
        if not spool or spool["on_hand"] <= 0:
            raise Refused("no_spool", spool_type_id)

        weights = dict(conn.execute(f"SELECT sku, unit_weight_kg FROM items WHERE sku IN ({','.join('?' * len(cargo))})",
                                    list(cargo)).fetchall())
        cargo_kg = round(sum(weights[s] * q for s, q in cargo.items()), 3)
        post_x, post_y = _post(conn)
        distance = round(math.hypot(req["x_km"] - post_x, req["y_km"] - post_y), 3)
        n = conn.execute("SELECT COUNT(*) FROM flights").fetchone()[0] + 1
        flight_id = f"F-{n}"
        conn.execute("INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, "
                     "distance_km, cargo_kg, approved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (flight_id, request_id, drone_id, spool_type_id, req["x_km"], req["y_km"], distance, cargo_kg, now()))
        conn.executemany("INSERT INTO flight_cargo (flight_id, sku, loaded) VALUES (?, ?, ?)",
                         [(flight_id, s, q) for s, q in cargo.items()])
        conn.execute("UPDATE fleet SET status = 'in_flight', status_reason = NULL WHERE drone_id = ?", (drone_id,))
        append_event(conn, "proposal_approved", request_id=request_id, flight_id=flight_id,
                     payload={**(payload or {}), "drone_id": drone_id, "spool_type_id": spool_type_id,
                              "items": cargo, "distance_km": distance, "cargo_kg": cargo_kg})
    return flight_id


# Operator decisions on proposals (IDE chat or a UI) ---------------------------------

REJECTIONS = ("skip", "drone_unavailable", "hold", "other")
_ROUND = "json_extract({}.payload, '$.round_id')"


def closed_by(conn, proposal_id):
    """The event that closed a proposal: the next event of its round (a decision,
    a refusal or the round's end). None while the proposal is open."""
    # shortcut: scans the events after the proposal; index payload.round_id if the log grows past a demo
    return conn.execute(f"SELECT n.* FROM events e JOIN events n ON n.id > e.id AND {_ROUND.format('n')} = "
                        f"{_ROUND.format('e')} WHERE e.id = ? ORDER BY n.id LIMIT 1", (proposal_id,)).fetchone()


def open_proposals(conn):
    """`proposal_made` events nobody has decided yet: each is the newest event of its round."""
    return conn.execute(f"SELECT e.* FROM events e WHERE e.type = 'proposal_made' AND NOT EXISTS (SELECT 1 FROM "
                        f"events n WHERE n.id > e.id AND {_ROUND.format('n')} = {_ROUND.format('e')}) "
                        "ORDER BY e.id").fetchall()


CHANGE_KEYS = ("drone_id", "spool_type_id", "items")


def decide(conn, proposal_id, decision, reason_text="", via="ide", changes=None):
    """The operator's decision on an open proposal: the one place a decision is
    written, whichever side made it (`via`: "ide" or "ui").

    `proposal_id` is the id of a `proposal_made` event; the flight and its numbers
    are read from that event, never from the caller. `decision` is "approve" or
    one of REJECTIONS ("other" needs `reason_text`). Approve returns
    {"flight_id"} (plus "new_request_id" for the clear part of a
    needs_clarification request, #40); when the flight is refused,
    `proposal_refused` is written and the refusal raised. A rejection writes
    `proposal_rejected`, then holds the request or takes the drone out; it
    returns {} or {"unchanged": why} when that follow-up was refused (the
    rejection stands).

    `changes` (#85, approve only) = {drone_id?, spool_type_id?, items?}: the operator's
    edit, which replaces those values of the proposal. The flight is then checked by
    `approve_flight` as always; `proposal_approved` gets `edited` and, when edited,
    `original`. None, {} or values equal to the proposal's mean no edit."""
    if decision != "approve" and decision not in REJECTIONS:
        raise Refused("bad_decision", repr(decision))
    if changes is not None and not isinstance(changes, dict):
        raise Refused("bad_decision", "changes must be an object")
    if changes:
        if decision != "approve":
            raise Refused("bad_decision", "changes only with approve")
        unknown = sorted(set(changes) - set(CHANGE_KEYS))
        if unknown:
            raise Refused("bad_decision", f"unknown changes: {', '.join(map(str, unknown))}")
        if any(k in changes and not (isinstance(changes[k], str) and changes[k].strip())
               for k in ("drone_id", "spool_type_id")) or ("items" in changes and not isinstance(changes["items"], dict)):
            raise Refused("bad_decision", "drone_id and spool_type_id are text, items is {sku: quantity}")
    if not isinstance(reason_text, str) or (decision == "other" and not reason_text.strip()):
        raise Refused("bad_decision", "other needs reason_text")
    if type(proposal_id) is not int:  # from a UI's JSON: anything else would fail inside SQLite
        raise Refused("unknown_proposal", repr(proposal_id))
    with tx(conn):  # the open check and everything the decision writes: one transaction, so decided once
        row = conn.execute("SELECT payload FROM events WHERE id = ? AND type = 'proposal_made'",
                           (proposal_id,)).fetchone()
        if not row:
            raise Refused("unknown_proposal", str(proposal_id))
        closed = closed_by(conn, proposal_id)
        if closed:
            side = json.loads(closed["payload"]).get("via")
            raise Refused("already_decided", f"{closed['type']}{f' via {side}' if side else ''} at {closed['at']}")
        made = {k: v for k, v in json.loads(row["payload"]).items() if k != "card"}
        proposal = made["proposal"]
        rid = proposal["request_id"]
        original = {k: proposal[k] for k in CHANGE_KEYS}
        flown = {**original, **(changes or {})}
        flies = (flown["drone_id"], flown["spool_type_id"], flown["items"])
        edited = flown != original
        if decision != "approve":
            append_event(conn, "proposal_rejected", request_id=rid,
                         payload={"round_id": made["round_id"], "attempt": made["attempt"], "proposal": proposal,
                                  "reason_tag": decision, "reason_text": reason_text, "via": via})
            try:  # the rejection is logged first: it stands even when the store will not act on it
                if decision == "hold":
                    hold_request(conn, rid, "operator: hold")
                elif decision == "drone_unavailable":
                    set_drone_status(conn, proposal["drone_id"], "maintenance", "operator: unavailable")
            except Refused as refusal:  # both refuse before they write anything
                return {"unchanged": str(refusal)}
            return {}
        facts = {**{k: v for k, v in made.items() if k != "proposal"}, "via": via, "edited": edited}
        if edited:
            facts["original"] = original
        conn.execute("SAVEPOINT approval")
        try:
            # the state the card showed: answered meanwhile means a refusal, not a different flight
            if any(c.get("check") == "request" and c.get("state") == "needs_clarification"
                   for c in made.get("checks", [])):
                return split_and_approve(conn, rid, *flies, payload=facts)
            return {"flight_id": approve_flight(conn, rid, *flies, payload=facts)}
        except Refused as refusal:
            conn.execute("ROLLBACK TO approval")  # undoes a split too; the refusal is committed: it closes the proposal
            append_event(conn, "proposal_refused", request_id=rid,
                         payload={**made, "via": via, "refusal": refusal.reason, "detail": refusal.detail,
                                  **({"changes": changes} if edited else {})})
            refused = refusal
    raise refused


def start_flight(conn, flight_id, expected_min, at=None):
    """Simulator: the drone took off."""
    at = at or now()
    with tx(conn):
        f = _flight(conn, flight_id)
        if f["status"] != "approved":
            raise Refused("not_approved", f"{flight_id} is {f['status']}")
        conn.execute("UPDATE flights SET status = 'in_flight', departed_at = ?, expected_min = ? WHERE flight_id = ?",
                     (at, expected_min, flight_id))
        append_event(conn, "flight_in_flight", request_id=f["request_id"], flight_id=flight_id,
                     payload={"drone_id": f["drone_id"], "expected_min": expected_min}, at=at)


def mark_overdue(conn, flight_id, at=None):
    """Simulator: no report after 2 × expected time (F3)."""
    at = at or now()
    with tx(conn):
        f = _flight(conn, flight_id)
        if f["status"] != "in_flight":
            raise Refused("not_in_flight", f"{flight_id} is {f['status']}")
        conn.execute("UPDATE flights SET status = 'overdue' WHERE flight_id = ?", (flight_id,))
        append_event(conn, "flight_overdue", request_id=f["request_id"], flight_id=flight_id,
                     payload={"drone_id": f["drone_id"], "expected_min": f["expected_min"]}, at=at)


def report_flight(conn, report):
    """Simulator or operator: how the flight ended. `report` has the OVERVIEW §5
    shape: flight_id, outcome, cause, dropped [{sku, qty}], at_km, source,
    reported_at. One report per flight; a repeat is refused."""
    fid, outcome = report["flight_id"], report["outcome"]
    if outcome not in OUTCOMES:
        raise Refused("bad_outcome", outcome)
    source = report.get("source", "simulator")
    if source not in ("simulator", "operator"):
        raise Refused("bad_report", f"source {source!r}")
    given = report.get("dropped")
    if given is not None and not all(isinstance(d, dict) and _count(d.get("qty"), allow_zero=True) for d in given):
        raise Refused("bad_report", f"dropped {given!r}")
    at = report.get("reported_at") or now()
    with tx(conn):
        f = _flight(conn, fid)
        if f["status"] not in ("approved", "in_flight", "overdue"):
            raise Refused("already_reported", f"{fid} is {f['status']}")
        loaded = {r["sku"]: r["loaded"] for r in conn.execute("SELECT sku, loaded FROM flight_cargo WHERE flight_id = ?", (fid,))}
        dropped = {d["sku"]: d["qty"] for d in given or []}
        if outcome == "delivered" and given is None:
            dropped = dict(loaded)  # no list at all: everything was dropped; [] means nothing was
        for sku, qty in dropped.items():
            if qty > loaded.get(sku, 0):
                raise Refused("over_loaded", f"{sku}: dropped {qty} > loaded {loaded.get(sku, 0)}")
        if outcome != "delivered" and any(dropped.values()):
            raise Refused("dropped_not_delivered", outcome)
        conn.executemany("UPDATE flight_cargo SET dropped = ? WHERE flight_id = ? AND sku = ?",
                         [(dropped.get(s, 0), fid, s) for s in loaded])
        conn.execute("UPDATE flights SET status = ?, outcome = ?, cause = ?, at_km = ?, report_source = ?, ended_at = ? "
                     "WHERE flight_id = ?",
                     (outcome, outcome, report.get("cause"), report.get("at_km"), source, at, fid))
        conn.execute("UPDATE fleet SET status = ?, status_reason = ? WHERE drone_id = ?",
                     ("lost", report.get("cause"), f["drone_id"]) if outcome == "lost" else ("ready", None, f["drone_id"]))
        append_event(conn, "flight_report", request_id=f["request_id"], flight_id=fid, at=at,
                     payload={"drone_id": f["drone_id"], "outcome": outcome, "cause": report.get("cause"),
                              "dropped": [{"sku": s, "qty": q} for s, q in dropped.items() if q],
                              "at_km": report.get("at_km"), "source": source})


# Helpers ----------------------------------------------------------------------

def _saved_request(conn, rid):
    """The request as stored, for event payloads (/why shows the version used)."""
    saved = dict(conn.execute(f"SELECT {', '.join(REQUEST_FIELDS)} FROM requests WHERE id = ?", (rid,)).fetchone())
    saved["items"] = [dict(r) for r in conn.execute(
        "SELECT sku, requested, quote FROM request_items WHERE request_id = ? ORDER BY sku", (rid,))]
    saved["unclear_items"] = [dict(r) for r in conn.execute(
        "SELECT sku, quote, question FROM request_unclear_items WHERE request_id = ? ORDER BY sku", (rid,))]
    return saved


def _count(q, allow_zero=False):
    """A whole number of units: int (not bool), > 0 or >= 0."""
    return isinstance(q, int) and not isinstance(q, bool) and (q >= 0 if allow_zero else q > 0)


def _flight(conn, flight_id):
    f = conn.execute("SELECT * FROM flights WHERE flight_id = ?", (flight_id,)).fetchone()
    if not f:
        raise Refused("unknown_flight", flight_id)
    return f


def _refuse_missing(conn, table, key, value, otherwise):
    if not conn.execute(f"SELECT 1 FROM {table} WHERE {key} = ?", (value,)).fetchone():
        raise Refused(f"unknown_{table.rstrip('s')}", value)
    raise Refused(otherwise, value)


def _post(conn):
    """Post coordinates from kb_params if the KB is loaded, else (0, 0)."""
    try:
        rows = dict(conn.execute("SELECT key, value_num FROM kb_params WHERE key IN ('post_x_km', 'post_y_km')").fetchall())
    except Exception:
        return 0.0, 0.0
    return rows.get("post_x_km", 0.0), rows.get("post_y_km", 0.0)


def seed(conn, data):
    """Load starting state: {"fleet": [...], "spools": {...}, "stock": {...}, "landmarks": [...]}."""
    with tx(conn):
        conn.executemany("INSERT INTO fleet (drone_id, type_id) VALUES (?, ?) ON CONFLICT (drone_id) DO UPDATE SET type_id = excluded.type_id",
                         [(d["drone_id"], d["type_id"]) for d in data.get("fleet", [])])
        conn.executemany("INSERT INTO spools (spool_type_id, initial_qty) VALUES (?, ?) "
                         "ON CONFLICT (spool_type_id) DO UPDATE SET initial_qty = excluded.initial_qty",
                         list(data.get("spools", {}).items()))
        conn.executemany("INSERT INTO stock (sku, initial_qty) VALUES (?, ?) "
                         "ON CONFLICT (sku) DO UPDATE SET initial_qty = excluded.initial_qty",
                         list(data.get("stock", {}).items()))
        for lm in data.get("landmarks", []):
            conn.execute("INSERT INTO landmarks (name, x_km, y_km, note) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT (name) DO UPDATE SET x_km = excluded.x_km, y_km = excluded.y_km, note = excluded.note",
                         (lm["name"], lm["x_km"], lm["y_km"], lm.get("note")))
            conn.executemany("INSERT OR REPLACE INTO landmark_aliases (alias, name) VALUES (?, ?)",
                             [(a.lower(), lm["name"]) for a in lm.get("aliases", [])])
        append_event(conn, "store_seeded", payload={k: len(v) for k, v in data.items()})


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

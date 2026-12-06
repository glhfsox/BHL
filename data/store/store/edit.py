"""Operator edits of an existing request (#84): correct it, merge a repeat, cancel it.

The operator's edit is the truth: written straight to the store, no model call.
Each function is one transaction; a refusal writes nothing."""
import math

from .db import append_event, now, tx
from .manual import OPERATOR_QUOTE, _items, _quantity
from .ops import Refused, _saved_request, save_request

CHANGE_KEYS = ("items", "place", "casualties")
IN_THE_AIR = ("approved", "in_flight", "overdue")


def edit_request(conn, request_id, changes, via="ui", reason_text=""):
    """Correct a request. `changes` = {items?: [{sku, quantity|None}], place?: {x_km, y_km, note?},
    casualties?: int}; {} confirms it as is. Status and question are derived afterwards:
    "Where are you?" without a place plus the question of every item without a quantity;
    intake's free-text question counts as answered. Returns {"request_id", "state"}."""
    if not isinstance(changes, dict):
        raise Refused("bad_changes", "changes must be an object")
    unknown = sorted(set(changes) - set(CHANGE_KEYS))
    if unknown:
        raise Refused("bad_changes", f"unknown keys: {', '.join(map(str, unknown))}")
    with tx(conn):
        req = _open_request(conn, request_id)
        before = _saved_request(conn, request_id)
        update = {"id": request_id}
        items, unclear = _old_items(conn, request_id), _old_unclear(conn, request_id)
        if "items" in changes:
            items, unclear = _new_items(conn, request_id, changes["items"], items, unclear)
            update.update(items=list(items.values()), unclear_items=list(unclear.values()))
        place = req["x_km"] is not None
        if "place" in changes:
            update.update(_place(changes["place"]))
            place = True
        if "casualties" in changes:
            if not _quantity(changes["casualties"], minimum=0):
                raise Refused("bad_casualties", repr(changes["casualties"]))
            update.update(casualties=changes["casualties"], casualties_quote=OPERATOR_QUOTE)
        update.update(_derived(place, unclear))
        save_request(conn, update, source="operator", extra={
            "via": via, "reason_text": reason_text or "", "before": before,
            "changed": _changed(before, update)})
        return {"request_id": request_id, "state": _state(conn, request_id)}


def merge_request(conn, request_id, into, via="ui"):
    """The operator confirms that `request_id` repeats `into`: its items are applied to `into`
    with the repeat rule of manual recovery (a stated quantity replaces, other items stay, an
    unclear item is added only when `into` has no quantity for it), its place and casualties
    fill what `into` lacks, its inbox links move over, and it is cancelled (`merged_into`).
    Returns {"request_id": into, "state"}."""
    if request_id == into:
        raise Refused("same_request", request_id)
    with tx(conn):
        _open_request(conn, request_id)
        target = _open_request(conn, into)
        if _in_the_air(conn, request_id):
            raise Refused("merge_in_flight", request_id)
        before = _saved_request(conn, into)
        items, unclear = _old_items(conn, into), _old_unclear(conn, into)
        for sku, row in _old_items(conn, request_id).items():
            items[sku] = row
            unclear.pop(sku, None)
        for sku, row in _old_unclear(conn, request_id).items():
            if sku not in items:
                unclear.setdefault(sku, row)
        _below_sent(conn, into, items)
        update = {"id": into, "items": list(items.values()), "unclear_items": list(unclear.values())}
        src = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
        place = target["x_km"] is not None
        if not place and src["x_km"] is not None:
            update.update(x_km=src["x_km"], y_km=src["y_km"], location_source=src["location_source"],
                          location_note=src["location_note"])
            place = True
        if not target["casualties"] and src["casualties"]:
            update.update(casualties=src["casualties"], casualties_quote=src["casualties_quote"])
        update.update(_derived(place, unclear))
        conn.execute("INSERT OR IGNORE INTO request_messages (request_id, inbox_id) "
                     "SELECT ?, inbox_id FROM request_messages WHERE request_id = ?", (into, request_id))
        save_request(conn, update, source="operator", extra={
            "via": via, "before": before, "merged_from": request_id,
            "changed": _changed(before, update)})
        cancel_request(conn, request_id, f"merged into {into}", via=via, merged_into=into)
        return {"request_id": into, "state": _state(conn, into)}


def cancel_request(conn, request_id, reason_text, via="ui", merged_into=None):
    """Duplicate, wrong or no longer needed: the request is closed and leaves the queue.
    A pending hold is left as is. Refused while a flight to it is in the air."""
    if merged_into is None and not (isinstance(reason_text, str) and reason_text.strip()):
        raise Refused("bad_reason", "say why the request is cancelled")
    with tx(conn):
        _open_request(conn, request_id)
        if _in_the_air(conn, request_id):
            raise Refused("cancel_in_flight", f"{request_id}: report its flight first")
        t = now()
        conn.execute("UPDATE requests SET cancelled_at = ?, cancelled_reason = ?, merged_into = ?, updated_at = ? "
                     "WHERE id = ?", (t, reason_text, merged_into, t, request_id))
        append_event(conn, "request_cancelled", request_id=request_id,
                     payload={"reason_text": reason_text, "via": via, "merged_into": merged_into})
    return {}


# Helpers ----------------------------------------------------------------------

def _open_request(conn, request_id):
    req = conn.execute("SELECT r.*, s.state FROM requests r JOIN v_request_state s ON s.request_id = r.id "
                       "WHERE r.id = ?", (request_id,)).fetchone()
    if not req:
        raise Refused("unknown_request", str(request_id))
    if req["state"] == "closed":
        raise Refused("request_closed", request_id)
    return req


def _in_the_air(conn, request_id):
    return conn.execute(f"SELECT 1 FROM flights WHERE request_id = ? AND status IN ({','.join('?' * len(IN_THE_AIR))})",
                        (request_id, *IN_THE_AIR)).fetchone() is not None


def _state(conn, request_id):
    return conn.execute("SELECT state FROM v_request_state WHERE request_id = ?", (request_id,)).fetchone()["state"]


def _old_items(conn, request_id):
    return {r["sku"]: dict(r) for r in conn.execute(
        "SELECT sku, requested, quote FROM request_items WHERE request_id = ? ORDER BY sku", (request_id,))}


def _old_unclear(conn, request_id):
    return {r["sku"]: dict(r) for r in conn.execute(
        "SELECT sku, quote, question FROM request_unclear_items WHERE request_id = ? ORDER BY sku", (request_id,))}


def _new_items(conn, request_id, rows, old_items, old_unclear):
    """The operator's whole item list. An unchanged item keeps its quote (and question)."""
    items, unclear = _items({"items": rows})
    known = {r["sku"] for r in conn.execute("SELECT sku FROM items")}
    missing = sorted((set(items) | set(unclear)) - known)
    if missing:
        raise Refused("unknown_sku", ", ".join(missing))
    for sku, row in items.items():
        if sku in old_items and old_items[sku]["requested"] == row["requested"]:
            row["quote"] = old_items[sku]["quote"]
    for sku in unclear:
        if sku in old_unclear:
            unclear[sku] = old_unclear[sku]
    _below_sent(conn, request_id, items)
    return items, unclear


def _below_sent(conn, request_id, items):
    """A quantity may not drop below what has been delivered or is in the air."""
    for r in conn.execute("SELECT sku, delivered + in_flight AS sent FROM v_item_needs WHERE request_id = ?",
                          (request_id,)):
        if r["sent"] > 0:
            quantity = items[r["sku"]]["requested"] if r["sku"] in items else 0
            if quantity < r["sent"]:
                raise Refused("below_sent", f"{r['sku']}: {quantity} < {r['sent']} sent")


def _place(place):
    x, y = place.get("x_km") if isinstance(place, dict) else None, place.get("y_km") if isinstance(place, dict) else None
    if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 2**53 - 1 for v in (x, y)):
        raise Refused("bad_location", "give both x_km and y_km as numbers")
    note = place.get("note")
    if note is not None and not isinstance(note, str):
        raise Refused("bad_location", "note is text")
    return {"x_km": x, "y_km": y, "location_source": "operator", "location_note": note}


def _derived(has_place, unclear):
    """Status and question follow from what is still missing; intake's free text is dropped."""
    questions = ([] if has_place else ["Where are you?"]) + [u["question"] for u in unclear.values()]
    return {"status": "needs_clarification" if questions else "open", "clarification": " ".join(questions) or None}


def _changed(before, update):
    """Which parts of the request this edit really changed (`update` is what gets saved)."""
    def by_sku(rows):
        return sorted(rows, key=lambda r: r["sku"])

    names = []
    if "items" in update and (by_sku(update["items"]) != by_sku(before["items"])
                              or by_sku(update["unclear_items"]) != by_sku(before["unclear_items"])):
        names.append("items")
    if any(k in update and update[k] != before[k] for k in ("x_km", "y_km", "location_source", "location_note")):
        names.append("place")
    if "casualties" in update and update["casualties"] != before["casualties"]:
        names.append("casualties")
    return names

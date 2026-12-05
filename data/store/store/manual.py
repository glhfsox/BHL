"""Operator recovery of messages that automated intake could not process."""
import math

from .db import tx
from .ops import Refused, save_request

OPERATOR_QUOTE = "entered by operator"


def _quantity(value, *, minimum=1):
    return type(value) is int and minimum <= value <= 2**53 - 1


def _items(payload):
    rows = payload.get("items")
    if not isinstance(rows, list) or not rows:
        raise Refused("bad_items", "Enter at least one item.")
    items, unclear = {}, {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("sku"), str) or not row["sku"].strip():
            raise Refused("bad_items", "Select an item from the catalog.")
        sku, quantity = row["sku"], row.get("quantity")
        if sku in items or sku in unclear:
            raise Refused("item_twice", sku)
        item = {"sku": sku, "quote": OPERATOR_QUOTE}
        if quantity is None:
            unclear[sku] = {**item, "question": f"What quantity is needed for {sku}?"}
        elif _quantity(quantity):
            items[sku] = {**item, "requested": quantity}
        else:
            raise Refused("bad_quantity", sku)
    return items, unclear


def _new_request(conn, payload, received_at):
    sender = payload.get("sender")
    if not isinstance(sender, str) or not sender.strip():
        raise Refused("bad_sender", "Enter the sender's call sign.")
    x, y = payload.get("xKm"), payload.get("yKm")
    if (x is None) != (y is None) or any(
        type(value) not in (int, float) or abs(value) > 2**53 - 1 or not math.isfinite(value)
        for value in (x, y) if value is not None
    ):
        raise Refused("bad_location", "Enter both grid coordinates, or leave both blank.")
    casualties = payload.get("casualties")
    if casualties is not None and not _quantity(casualties, minimum=0):
        raise Refused("bad_casualties", "Enter a nonnegative whole number.")
    last_id = conn.execute(
        "SELECT MAX(CAST(substr(id, 3) AS INTEGER)) FROM requests WHERE id LIKE 'R-%' AND id NOT LIKE '%.%'"
    ).fetchone()[0]
    return {"id": f"R-{(last_id or 0) + 1}", "received_at": received_at, "sender": sender.strip(),
            "x_km": x, "y_km": y, "location_source": "operator" if x is not None else None,
            "casualties": casualties, "clarification": "Where are you?" if x is None else None}


def _update_request(conn, target, items, unclear):
    request = conn.execute(
        """SELECT r.id, r.x_km, r.clarification, s.state FROM requests r
           JOIN v_request_state s ON s.request_id = r.id WHERE r.id = ?""", (target,)
    ).fetchone()
    if request is None or request["state"] not in ("open", "needs_clarification"):
        raise Refused("request_unavailable", "Select an open request or one awaiting clarification.")
    old_items = conn.execute(
        "SELECT sku, requested, quote FROM request_items WHERE request_id = ?", (target,)
    )
    old_unclear = list(conn.execute(
        "SELECT sku, quote, question FROM request_unclear_items WHERE request_id = ? ORDER BY rowid", (target,)
    ))
    # A repeat replaces only the quantities it states. A vague repeat keeps a known quantity.
    for row in old_items:
        sku = row["sku"]
        unclear.pop(sku, None)
        items.setdefault(sku, dict(row))
    for row in old_unclear:
        if row["sku"] not in items:
            unclear.setdefault(row["sku"], dict(row))
    question = request["clarification"] or ""
    item_questions = " ".join(row["question"] for row in old_unclear)
    if question == item_questions:
        question = ""
    elif item_questions:
        question = question.removesuffix(f" {item_questions}")
    if request["x_km"] is None and not question:
        question = "Where are you?"
    needs_review = request["state"] == "needs_clarification" and not old_unclear
    return {"id": target, "clarification": question or None,
            "status": "needs_clarification" if needs_review else "open"}


def recover_failed_inbox(conn, payload):
    """Save an operator's new request or explicit repeat as one failed → done transition."""
    if not isinstance(payload, dict) or not _quantity(payload.get("inboxId")):
        raise Refused("bad_inbox_id")
    inbox_id = payload["inboxId"]
    mode, target = payload.get("mode"), payload.get("requestId")
    with tx(conn):
        inbox = conn.execute("SELECT status, received_at FROM inbox WHERE id = ?", (inbox_id,)).fetchone()
        if inbox is None:
            raise Refused("unknown_inbox")
        if inbox["status"] != "failed":
            raise Refused("inbox_not_failed")
        items, unclear = _items(payload)
        if mode == "new" and target is None:
            request = _new_request(conn, payload, inbox["received_at"])
        elif mode == "repeat" and isinstance(target, str) and target.strip():
            request = _update_request(conn, target, items, unclear)
        else:
            raise Refused("bad_target", "Choose a new request or select an existing request for a repeat.")
        questions = dict.fromkeys(filter(None, [request["clarification"], *(row["question"] for row in unclear.values())]))
        request.update(status="needs_clarification" if questions else request.get("status", "open"),
                       clarification=" ".join(questions) or None,
                       items=list(items.values()), unclear_items=list(unclear.values()))
        save_request(conn, request, inbox_id=inbox_id, source="operator")
        return request["id"]

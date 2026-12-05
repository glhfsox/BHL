"""One /next round and the operator's commands, on the shared store (contracts/data/store.md).

No ACP here. The caller gives three functions: compose(db, round) returns the next proposal or None (the model, or a
list from a file in tests), ask(title) returns the operator's option id (None when the dialog was cancelled) and
done(ok), awaited once an approval was carried out or refused, say(text) writes to the chat. Events this module
appends: contracts/ai/events.md. A decision is written by store.decide, the same call a UI makes (#71): while a card
waits for the click here, the other side may decide it, and the round then goes on from what was recorded.
"""

import asyncio
import json
from uuid import uuid4

import store

from . import state
from .card import amounts, card, check_line, failed, flight_card, lost, plain
from .numbers import ModelDown, Unusable
from .round import MAX_STRIKES, Round, State

OPTIONS = {  # option id -> button text; every id but "approve" is also the rejection's reason_tag
    "approve": "Approve",
    "skip": "Skip for now",
    "drone_unavailable": "Drone unavailable",
    "hold": "Hold request",
    "other": "Other reason…",
}
ENDINGS = {
    State.EXHAUSTED: "Three proposals rejected, nothing is planned. /next starts a new round.",
    State.NOTHING: "Nothing to propose.",
    State.CANCELLED: "Round cancelled.",
}
POLL_SECONDS = 1.0  # how often an open card looks for a decision made on the other side
SIDES = {"ui": "the UI", "ide": "the IDE chat"}  # `via` of a decision -> how the chat names that side
APPROVED_ELSEWHERE = "approved elsewhere"  # the message of the cancellation that withdraws ask()'s dialog
ELSEWHERE = "decided elsewhere"  # instead of an option id: the other side closed the proposal first
SHAPE = 'a proposal is {"request_id": str, "drone_id": str, "spool_type_id": str, "items": {sku: quantity}}'


def _proposals(path: str):
    try:
        with open(path, encoding="utf-8") as file:
            return iter(json.load(file))
    except (OSError, ValueError, TypeError) as error:
        raise Unusable(f"cannot read the proposals in {path}: {error}") from error


def scripted(path: str):
    """Stands in for the model: the proposals of a JSON file, in order, one per call; then None."""
    left = None

    async def compose(db, round: Round) -> dict | None:
        nonlocal left
        if left is None:
            left = _proposals(path)
        return next(left, None)

    return compose


def shaped(proposal) -> dict:
    ids = ("request_id", "drone_id", "spool_type_id")
    if not (
        isinstance(proposal, dict)
        and all(isinstance(proposal.get(key), str) for key in ids)
        and isinstance(proposal.get("items"), dict)
        and all(isinstance(sku, str) for sku in proposal["items"])
    ):
        raise Unusable(f"{SHAPE}; got {proposal!r}")
    return {key: proposal[key] for key in (*ids, "items")}


async def next_round(db, compose, ask, say, via: str = "ide") -> Round:
    """via: the side that asked for the round, "ide" or "ui" (agent.cli)."""
    round = Round(uuid4().hex[:8])
    store.append_event(db, "round_started", payload={"round_id": round.id, "via": via})
    await play(db, round, compose, ask, say)
    return round


async def play(db, round: Round, compose, ask, say) -> None:
    """Run the round until it ends or waits for the operator's own words (State.AWAITING_REASON)."""
    while round.state is State.COMPOSING:
        queue = [r["request_id"] for r in state.queue(db)]  # also fails here, not as a "bad proposal", on a KB problem
        proposal = None
        try:
            proposal = await compose(db, round)
            if proposal is None:
                round.nothing()
                break
            proposal = shaped(proposal)
            result = state.check(db, proposal)
        except Unusable as error:  # what the model got wrong; it is told and tries again
            # it echoes the output: keep the chat and the next prompt short
            said = proposal.get("request_id") if isinstance(proposal, dict) else None
            round.model_failed(str(error)[:300], error.request_id or said)
            continue
        except ModelDown as error:
            round.broken(f"the model did not answer: {error}")
            break
        if not round.propose(proposal):
            continue
        request = state.request(db, proposal["request_id"])
        facts = {"round_id": round.id, "attempt": round.attempt, "score": request["score"], **result}
        on_hand = {item["sku"]: item["on_hand"] for item in state.stock(db)["items"]}
        rid = request["request_id"]
        place = f"{queue.index(rid) + 1} of {len(queue)}" if rid in queue else "not in the queue"
        text = card(request, proposal, result, on_hand, f"{round.attempt} of 3", place)
        # the card text goes in the event: a UI shows the operator exactly what the IDE chat shows
        shown = store.append_event(db, "proposal_made", request_id=rid, payload={**facts, "proposal": proposal, "card": text})
        await say(text)
        title = f"Send to {plain(request['sender'] or rid)} with {proposal['drone_id']}"
        if bad := failed(result):
            title += f" — {len(bad)} checks FAILED: {', '.join(bad)}"
        choice, done = await _answer(db, shown, ask(title))
        if choice == "other":
            round.reject("other")
            await say("Why not? Type the reason, or /cancel to drop the round.")
            return
        mine, done = None, done if choice == "approve" else None  # ask() has closed every other dialog itself
        if choice in OPTIONS:
            try:
                mine = await _decide(db, shown, choice, "", say)
            except BaseException:
                if done:
                    await done(False)
                raise
        elif choice != ELSEWHERE and not store.closed_by(db, shown):
            round.cancel()  # the dialog was cancelled, or the client sent an option that does not exist
            break  # had the other side decided just before, that would stand: _apply below
        await _apply(db, round, shown, mine, done, say)
    await _ended(db, round, say)


async def _answer(db, proposal_id: int, asking) -> tuple:
    """ask()'s answer, or (ELSEWHERE, None) as soon as the other side has closed the proposal: the dialog is withdrawn."""

    async def closed() -> None:
        while not store.closed_by(db, proposal_id):
            await asyncio.sleep(POLL_SECONDS)

    asking, closing = asyncio.ensure_future(asking), asyncio.ensure_future(closed())
    try:
        await asyncio.wait({asking, closing}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        clicked = asking.done()
        event = None if clicked else store.closed_by(db, proposal_id)
        # the withdrawn dialog ends as what the other side recorded; nothing to cancel once the operator has clicked
        asking.cancel(APPROVED_ELSEWHERE if event and event["type"] == "proposal_approved" else None)
        closing.cancel()
    await asyncio.gather(asking, closing, return_exceptions=True)
    if clicked:
        return asking.result()
    closing.result()  # raises what stopped the watch, e.g. a database error
    return ELSEWHERE, None


def _shown(db, round: Round) -> int:
    """The event id of the round's last proposal: the card the operator is looking at."""
    sql = "SELECT MAX(id) FROM events WHERE type = 'proposal_made' AND json_extract(payload, '$.round_id') = ?"
    return db.execute(sql, (round.id,)).fetchone()[0]


async def _decide(db, proposal_id: int, choice: str, text: str, say) -> dict | None:
    """Record this side's decision. None when the proposal was closed without it: the other side decided first, or the
    store refused the flight (store.decide has logged that); _apply reads either from the log."""
    try:
        done = store.decide(db, proposal_id, choice, text, via="ide")
    except store.Refused as refusal:
        if refusal.reason == "already_decided":
            await say("This proposal was decided on the other side first: your answer is not recorded.")
        elif not store.closed_by(db, proposal_id):
            raise
        return None
    if "unchanged" in done:
        await say(f"Rejection recorded, but the store changed nothing ({done['unchanged']}).")
    return done


async def _apply(db, round: Round, proposal_id: int, mine: dict | None, done, say) -> None:
    """Move the round by the event that closed its proposal, whichever side wrote it. mine: what store.decide returned
    to this side; done: the dialog's own ending, when this side clicked Approve."""
    made = json.loads(db.execute("SELECT payload FROM events WHERE id = ?", (proposal_id,)).fetchone()["payload"])
    event = store.closed_by(db, proposal_id)
    payload, proposal = json.loads(event["payload"]), made["proposal"]
    there = "" if mine is not None else f"Decided in {SIDES.get(payload.get('via'), 'another session')}: "
    if done:  # this side's Approve dialog ends as what was recorded, also when the other side decided first
        await done(event["type"] == "proposal_approved")
    if event["type"] == "proposal_approved":
        round.approve()
        if mine is None:
            await say(f"{there}approved, flight {event['flight_id']} created.")
        else:
            waits = f" The unclear items wait in {mine['new_request_id']}." if "new_request_id" in mine else ""
            await say(f"Approved: flight {event['flight_id']} created.{waits}")
    elif event["type"] == "proposal_rejected":
        tag, words = payload["reason_tag"], payload["reason_text"]
        round.reject(tag)
        if tag == "other":
            round.reason(words)
        if there:
            await say(f"{there}rejected ({tag}{': ' + plain(words) if words else ''}).")
    elif event["type"] == "proposal_refused":
        refusal = store.Refused(payload["refusal"], payload["detail"])
        mine_too = payload.get("via") == "ide" and done is not None  # this side's own Approve: no "Decided in" prefix
        await say(f"{'' if mine_too else there}The store refused this flight ({refusal}). It costs no attempt.")
        before = next(c["state"] for c in made["checks"] if c["check"] == "request")  # the state the card showed
        changed = state.request(db, proposal["request_id"])["state"] != before  # the same flight may pass now
        round.refused(f"The store refused {json.dumps(proposal)}: {refusal}", remember=not changed)
    else:  # round_ended: only this process ends its own round, so nothing is left to decide
        round.cancel()


async def reason(db, round: Round, text: str, compose, ask, say) -> None:
    """The operator's own words after "Other reason…"; then the round goes on."""
    shown = _shown(db, round)
    if await _decide(db, shown, "other", text, say) is None:  # decided on the other side while the operator typed
        round.reason_dropped()
        await _apply(db, round, shown, None, None, say)
    else:
        round.reason(text)
    await play(db, round, compose, ask, say)


async def cancel(db, round: Round, say) -> None:
    if round.state is State.AWAITING_REASON and store.closed_by(db, _shown(db, round)):
        round.reason_dropped()  # decided on the other side meanwhile: that stands, e.g. an approved flight
        await _apply(db, round, _shown(db, round), None, None, say)
    round.cancel()
    await _ended(db, round, say)


async def _ended(db, round: Round, say) -> None:
    store.append_event(db, "round_ended", payload={"round_id": round.id, "state": round.state.value})
    if round.state is State.FAILED:
        why = round.notes[-2:] if round.strikes >= MAX_STRIKES else round.notes[-1:]
        queued = round.stuck in {r["request_id"] for r in state.queue(db)}  # else a hold would change nothing
        hint = f" If {round.stuck} keeps failing, /hold {round.stuck} takes it out of the queue." if queued else ""
        await say("No usable proposal: " + " | ".join(why) + hint)
    elif round.state in ENDINGS:
        await say(ENDINGS[round.state])


# Operator commands: each returns the reply; store.Refused is left to the caller ---------------------------------


def outcome(db, arg: str) -> str:
    """/outcome: flights not finished yet. /outcome F-7 delivered|lost|returned [cause]: the operator's report."""
    if not arg:
        flights = db.execute(
            "SELECT flight_id, request_id, drone_id, status, approved_at FROM flights"
            " WHERE status IN ('approved', 'in_flight', 'overdue') ORDER BY approved_at, flight_id"
        ).fetchall()
        lines = [f"{f['flight_id']}  {f['status']}  {f['request_id']}  {f['drone_id']}  since {f['approved_at']}" for f in flights]
        return "\n".join(lines) or "No flights to report."
    flight_id, _, rest = arg.partition(" ")
    result, _, cause = rest.strip().partition(" ")
    if not result:
        return "Usage: /outcome F-7 delivered|lost|returned [cause]"
    # shortcut: "delivered" means everything was dropped; a partial drop needs a dropped list, add it when asked for
    store.report_flight(
        db, {"flight_id": flight_id, "outcome": result, "cause": cause.strip() or None, "source": "operator"}
    )
    after = db.execute(
        "SELECT f.request_id, f.drone_id, d.status, s.state FROM flights f JOIN fleet d ON d.drone_id = f.drone_id"
        " JOIN v_request_state s ON s.request_id = f.request_id WHERE f.flight_id = ?",
        (flight_id,),
    ).fetchone()
    return (
        f"{flight_id} reported {result} by the operator. "
        f"Request {after['request_id']} is {after['state']}; drone {after['drone_id']} is {after['status']}."
    )


def release(db, arg: str) -> str:
    if not arg:
        return "Usage: /release R-12"
    try:
        store.release_request(db, arg)
    except store.Refused as refusal:
        if refusal.reason != "not_held":
            raise
        if not state.skipped(db, arg):
            return f"{arg} is neither held nor skipped: nothing to release."
        store.append_event(db, "skip_cleared", request_id=arg)
        return f"{arg} is no longer skipped."
    return f"{arg} is back in the queue."


def hold(db, arg: str) -> str:
    """/hold R-12: the operator takes a request out of the queue without a card, e.g. one the model keeps failing on."""
    if not arg:
        return "Usage: /hold R-12"
    store.hold_request(db, arg, "operator: hold")
    return f"{arg} is on hold: /release {arg} puts it back in the queue."


def drone(db, arg: str) -> str:
    drone_id, _, rest = arg.partition(" ")
    status, _, why = rest.strip().partition(" ")
    if not status:
        return "Usage: /drone D-3 ready|maintenance [reason]"
    store.set_drone_status(db, drone_id, status, why.strip() or "operator")
    return f"{drone_id} is now {status}."


# What happened since the operator last looked, and the record ---------------------------------------------------------

def last_event(db) -> int:
    return db.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]


def hold_for_losses(db) -> dict[str, str]:
    """Hold what the loss limit stops (state.to_hold_for_losses); {request id: the note for the operator}.

    Decided from the store on every command, so it does not depend on which chat saw the loss.
    """
    notes = {}
    for rid, n in state.to_hold_for_losses(db):
        try:
            store.hold_request(db, rid, f"agent: {n} flights lost to this place")
        except store.Refused:  # closed or held in the meantime: nothing to stop
            continue
        notes[rid] = f"{rid} is on hold: {n} flights lost to its place. The agent will not propose it; /release {rid} to try anyway."
    return notes


def reports(db, cursor: int) -> tuple[list[str], int]:
    """What the operator has not seen yet: a card per flight that ended or went overdue after event id `cursor`, a note
    per request the loss limit has just held; and the new cursor."""
    held, cards = hold_for_losses(db), []
    for event in store.events_after(db, cursor, ("flight_report", "flight_overdue")):
        cursor = event["id"]
        flight = db.execute("SELECT * FROM flights WHERE flight_id = ?", (event["flight_id"],)).fetchone()
        request = state.request(db, flight["request_id"])
        cargo = dict(db.execute("SELECT sku, loaded FROM flight_cargo WHERE flight_id = ?", (flight["flight_id"],)).fetchall())
        drone = db.execute("SELECT status FROM fleet WHERE drone_id = ?", (flight["drone_id"],)).fetchone()["status"]
        report = json.loads(event["payload"])
        note = held.pop(request["request_id"], None) if event["type"] == "flight_report" else None  # overdue cards have no Next
        cards.append(flight_card(event["type"], report, flight, cargo, request, drone, note))
    return cards + list(held.values()), cursor


def _event(e, p: dict) -> list[str]:
    """What one event of a request says, for /why: the first line, then details."""
    kind, flight = e["type"], e["flight_id"]
    if kind == "proposal_made":
        made, score = p["proposal"], p.get("score")
        load = ", ".join(f"{qty} {sku}" for sku, qty in made["items"].items())
        lines = [f"proposal, attempt {p['attempt']}: {made['drone_id']} · {made['spool_type_id']} · {load}"]
        if score:
            terms = " · ".join(f"{t['term']} +{t['points']:g}" for t in score["terms"])
            refs = ", ".join(dict.fromkeys(t["kb_ref"] for t in score["terms"]))
            lines.append(f"score {score['total']:g} = {terms}   [{refs}]")
        for c in p.get("checks") or []:
            lines.append(check_line(c) + (f"   [{c['kb_ref']}]" if c.get("kb_ref") else ""))
        return lines
    if kind in ("request_created", "request_updated"):
        return [f"request {kind[8:]} (inbox {p.get('inbox_id') or '-'})"]
    if kind == "request_split":
        return [f"split: the unclear items moved to {p.get('new_request_id')}"]
    side = " in the UI" if p.get("via") == "ui" else ""  # the IDE chat is where /why is read: only the other side is named
    if kind == "proposal_rejected":
        words = f' "{plain(p["reason_text"])}"' if p.get("reason_text") else ""
        return [f"operator rejected attempt {p.get('attempt')}{side}: {p.get('reason_tag')}{words}"]
    if kind == "proposal_refused":
        return [f"operator approved attempt {p.get('attempt')}{side}, the store refused: {p.get('refusal')}"]
    if kind == "proposal_approved":
        return [f"operator approved attempt {p.get('attempt')}{side} → flight {flight}"]
    if kind == "request_held":
        return [f"held: {plain(p.get('reason') or 'no reason given')}"]
    if kind == "request_released":
        return ["released by the operator"]
    if kind == "flight_in_flight":
        return [f"{flight} departed, expected {p.get('expected_min')} min"]
    if kind == "flight_overdue":
        return [f"{flight} overdue: no report in time"]
    if kind == "flight_report":
        cause = f" ({plain(p['cause'])})" if p.get("cause") else ""
        where = f" at {p['at_km']:g} km" if p.get("at_km") is not None else ""
        dropped = amounts({d["sku"]: d["qty"] for d in p.get("dropped") or []})
        return [f"{flight} {p.get('outcome')}{cause}{where}, dropped: {dropped} — reported by {p.get('source')}"]
    return [kind]


def _quote(text) -> str:
    return f' ("{plain(text)}")' if text else ""


def why(db, arg: str) -> str:
    """/why R-12 or /why F-7: message → request → score → checks → decisions → flights → reports, each with its source."""
    if not arg:
        return "Usage: /why R-12 or /why F-7"
    rid = arg
    if arg.startswith("F-"):
        row = db.execute("SELECT request_id FROM flights WHERE flight_id = ?", (arg,)).fetchone()
        if row is None:
            return f"No flight {arg}."
        rid = row["request_id"]
    r = db.execute("SELECT * FROM requests WHERE id = ?", (rid,)).fetchone()
    if r is None:
        return f"No request {arg}."
    lines = [f"WHY   request {rid}" + (f" (asked about flight {arg})" if arg != rid else "")]
    messages = db.execute(
        "SELECT i.id, i.received_at, i.text FROM request_messages m JOIN inbox i ON i.id = m.inbox_id"
        " WHERE m.request_id = ? ORDER BY i.id",
        (rid,),
    )
    lines += [f'message   inbox {m["id"]} at {m["received_at"]}: "{plain(m["text"])}"' for m in messages]
    place = f"({r['x_km']:g}, {r['y_km']:g} km)" if r["x_km"] is not None else "(no coordinates)"
    lines.append(f"request   from {plain(r['sender'] or 'unknown')}{_quote(r['sender_quote'])}")
    lines.append(f"          place {plain(r['location_note'] or '-')} {place}")
    lines.append(f"          {r['casualties'] or 0} wounded{_quote(r['casualties_quote'])}")
    items = db.execute("SELECT sku, requested, quote FROM request_items WHERE request_id = ? ORDER BY sku", (rid,))
    lines += [f"          {i['requested']} {i['sku']}{_quote(i['quote'])}" for i in items]
    unclear = db.execute("SELECT sku, quote, question FROM request_unclear_items WHERE request_id = ? ORDER BY sku", (rid,))
    lines += [f"          ? {u['sku']}{_quote(u['quote'])} — {plain(u['question'] or '')}" for u in unclear]
    for e in db.execute("SELECT * FROM events WHERE request_id = ? ORDER BY id", (rid,)):
        first, *more = _event(e, json.loads(e["payload"] or "{}"))
        lines.append(f"#{e['id']:<4} {e['hash'][:8]}  {e['at'][11:19]}  {first}")
        lines += [" " * 26 + text for text in more]
    return "```\n" + "\n".join(lines) + "\n```"


def _counts(db, sql: str) -> str:
    return ", ".join(f"{n} {what}" for what, n in db.execute(sql)) or "none"


def report(db) -> str:
    """/report: the shift so far (the whole store): requests, flights, what was delivered, lost and is left."""
    held = db.execute("SELECT COUNT(*) FROM v_request_state WHERE held").fetchone()[0]
    delivered = _counts(
        db,
        "SELECT c.sku, SUM(c.dropped) FROM flight_cargo c JOIN flights f ON f.flight_id = c.flight_id"
        " WHERE f.status = 'delivered' GROUP BY c.sku HAVING SUM(c.dropped) > 0 ORDER BY c.sku",
    )
    losses = []
    for f in db.execute("SELECT flight_id, cause, at_km FROM flights WHERE status = 'lost' ORDER BY flight_id"):
        cargo = dict(db.execute("SELECT sku, loaded FROM flight_cargo WHERE flight_id = ?", (f["flight_id"],)).fetchall())
        losses.append(f"{lost(f)}: {amounts(cargo)}")
    stock = [
        f"{s['sku']} {s['initial_qty']:g} → {s['on_hand']:g}" + (f" (lost {s['lost']:g})" if s["lost"] else "")
        for s in db.execute("SELECT * FROM v_stock ORDER BY sku")
    ]
    spools = [f"{s['spool_type_id']} {s['initial_qty']} → {s['on_hand']}" for s in db.execute("SELECT * FROM v_spools")]
    lines = [
        "SHIFT REPORT   everything in the store",
        "Requests:  " + _counts(db, "SELECT state, COUNT(*) FROM v_request_state GROUP BY state ORDER BY state")
        + f"; on hold {held}",
        "Flights:   " + _counts(db, "SELECT status, COUNT(*) FROM flights GROUP BY status ORDER BY status"),
        "Delivered: " + delivered,
        "Lost:      " + ("; ".join(losses) or "nothing"),
        "Stock:     " + ", ".join(stock),
        "Spools:    " + ", ".join(spools),
        "Drones:    " + _counts(db, "SELECT status, COUNT(*) FROM fleet GROUP BY status ORDER BY status"),
    ]
    return "```\n" + "\n".join(lines) + "\n```"

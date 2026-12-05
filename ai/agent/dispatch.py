"""One /next round and the operator's commands, on the shared store (contracts/data/store.md).

No ACP here. The caller gives three functions: compose(db, round) returns the next proposal or None (the model, or a
list from a file in tests), ask(title) returns the operator's option id (None when the dialog was cancelled) and
done(ok), awaited once an approval was carried out or refused, say(text) writes to the chat. Events this module
appends: contracts/ai/events.md.
"""

import json
from uuid import uuid4

import store

from . import state
from .card import card, failed, plain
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


async def next_round(db, compose, ask, say) -> Round:
    round = Round(uuid4().hex[:8])
    store.append_event(db, "round_started", payload={"round_id": round.id})
    await play(db, round, compose, ask, say)
    return round


async def play(db, round: Round, compose, ask, say) -> None:
    """Run the round until it ends or waits for the operator's own words (State.AWAITING_REASON)."""
    while round.state is State.COMPOSING:
        queue = [r["request_id"] for r in state.queue(db)]  # also fails here, not as a "bad proposal", on a KB problem
        try:
            proposal = await compose(db, round)
            if proposal is None:
                round.nothing()
                break
            proposal = shaped(proposal)
            result = state.check(db, proposal)
        except Unusable as error:  # what the model got wrong; it is told and tries again
            round.model_failed(str(error)[:300])  # it echoes the output: keep the chat and the next prompt short
            continue
        except ModelDown as error:
            round.broken(f"the model did not answer: {error}")
            break
        if not round.propose(proposal):
            continue
        request = state.request(db, proposal["request_id"])
        facts = {"round_id": round.id, "attempt": round.attempt, "score": request["score"], **result}
        store.append_event(db, "proposal_made", request_id=request["request_id"], payload={**facts, "proposal": proposal})
        on_hand = {item["sku"]: item["on_hand"] for item in state.stock(db)["items"]}
        rid = request["request_id"]
        place = f"{queue.index(rid) + 1} of {len(queue)}" if rid in queue else "not in the queue"
        await say(card(request, proposal, result, on_hand, f"{round.attempt} of 3", place))
        title = f"Send to {plain(request['sender'] or rid)} with {proposal['drone_id']}"
        if bad := failed(result):
            title += f" — {len(bad)} checks FAILED: {', '.join(bad)}"
        choice, done = await ask(title)
        if choice == "approve":
            flight = None
            try:
                flight = store.approve_flight(
                    db, rid, proposal["drone_id"], proposal["spool_type_id"], proposal["items"], payload=facts
                )
            except store.Refused as refusal:
                payload = {**facts, "proposal": proposal, "refusal": refusal.reason, "detail": refusal.detail}
                store.append_event(db, "proposal_refused", request_id=rid, payload=payload)
                await say(f"The store refused this flight ({refusal}). It costs no attempt.")
                round.refused(f"The store refused {json.dumps(proposal)}: {refusal}")
                continue
            finally:
                await done(flight is not None)
            round.approve()
            await say(f"Approved: flight {flight} created.")
        elif choice in OPTIONS:
            round.reject(choice)
            if round.state is State.AWAITING_REASON:
                await say("Why not? Type the reason, or /cancel to drop the round.")
                return
            await _rejected(db, round, say)
        else:  # the dialog was cancelled, or the client sent an option that does not exist
            round.cancel()
    await _ended(db, round, say)


async def reason(db, round: Round, text: str, compose, ask, say) -> None:
    """The operator's own words after "Other reason…"; then the round goes on."""
    round.reason(text)
    await _rejected(db, round, say)
    await play(db, round, compose, ask, say)


async def cancel(db, round: Round, say) -> None:
    round.cancel()
    await _ended(db, round, say)


async def _rejected(db, round: Round, say) -> None:
    last = round.rejected[-1]
    proposal, tag = last["proposal"], last["tag"]
    payload = {"round_id": round.id, "attempt": last["attempt"], "proposal": proposal, "reason_tag": tag}
    store.append_event(
        db, "proposal_rejected", request_id=proposal["request_id"], payload={**payload, "reason_text": last["text"]}
    )
    try:  # the decision is logged first: it stands even when the store will not act on it
        if tag == "hold":
            store.hold_request(db, proposal["request_id"], "operator: hold")
        elif tag == "drone_unavailable":
            store.set_drone_status(db, proposal["drone_id"], "maintenance", "operator: unavailable")
    except store.Refused as refusal:
        await say(f"Rejection recorded, but the store changed nothing ({refusal}).")


async def _ended(db, round: Round, say) -> None:
    store.append_event(db, "round_ended", payload={"round_id": round.id, "state": round.state.value})
    if round.state is State.FAILED:
        why = round.notes[-2:] if round.strikes >= MAX_STRIKES else round.notes[-1:]
        await say("No usable proposal: " + " | ".join(why))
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


def drone(db, arg: str) -> str:
    drone_id, _, rest = arg.partition(" ")
    status, _, why = rest.strip().partition(" ")
    if not status:
        return "Usage: /drone D-3 ready|maintenance [reason]"
    store.set_drone_status(db, drone_id, status, why.strip() or "operator")
    return f"{drone_id} is now {status}."

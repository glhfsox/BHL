"""One /next round and the operator's commands on the real store, with a scripted "model" and a scripted operator."""

import asyncio
import json

import pytest
import store
from storekit import TOWER, proposal, request

from agent import dispatch, state
from agent.round import State


class Operator:
    def __init__(self, *choices) -> None:
        self.choices, self.asked, self.said, self.closed = list(choices), [], [], []

    async def ask(self, title: str):
        self.asked.append(title)
        choice = self.choices.pop(0)
        return (choice() if callable(choice) else choice), self.done

    async def done(self, ok: bool) -> None:
        self.closed.append(ok)  # how each Approve dialog ended

    async def say(self, text: str) -> None:
        self.said.append(text)


def script(*proposals):
    left = iter(proposals)

    async def compose(db, round):
        return next(left, None)

    return compose


def play(db, operator: Operator, *proposals):
    return asyncio.run(dispatch.next_round(db, script(*proposals), operator.ask, operator.say))


def events(db, *types: str) -> list[tuple]:
    return [(e["type"], json.loads(e["payload"])) for e in store.events_after(db, 0, types or None)]


def flights(db) -> list[tuple]:
    return [tuple(f) for f in db.execute("SELECT flight_id, request_id, drone_id, status FROM flights")]


ROUND = ("round_started", "proposal_made", "proposal_approved", "proposal_rejected", "round_ended")


def test_approve_creates_the_flight_and_logs_the_round(db) -> None:
    request(db, "R-1", minutes=14, casualties=2, tourniquet=6, water_l=4)
    operator = Operator("approve")
    round = play(db, operator, proposal(tourniquet=6, water_l=1))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-1", "approved")]
    assert "NEXT DELIVERY   request R-1 → Birch-2" in operator.said[0]
    assert "partial, left for later: 3 water_l" in operator.said[0] and "= 127" in operator.said[0]
    assert operator.asked == ["Send to Birch-2 with D-1"] and operator.said[-1] == "Approved: flight F-1 created."
    log = events(db, *ROUND)
    assert [kind for kind, _ in log] == ["round_started", "proposal_made", "proposal_approved", "round_ended"]
    made, approved = log[1][1], log[2][1]
    assert made["proposal"] == proposal(tourniquet=6, water_l=1) and made["score"]["total"] == 127
    assert (approved["round_id"], approved["attempt"]) == (round.id, 1)
    assert [c["check"] for c in approved["checks"]] == ["weight", "battery", "fiber", "stock", "need", "drone", "request"]
    assert log[3][1] == {"round_id": round.id, "state": "approved"}


def test_approving_an_unclear_request_sends_its_clear_part_and_splits_off_the_rest(db) -> None:
    request(db, "R-1", status="needs_clarification", unclear=("water_l",), tourniquet=6)
    operator, start = Operator("approve"), dispatch.last_event(db)
    round = play(db, operator, proposal(tourniquet=6))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-1", "approved")]
    assert "request R-1 (clear part) → Birch-2" in operator.said[0]
    assert operator.said[-1] == "Approved: flight F-1 created. The unclear items wait in R-1.1."
    statuses = dict(db.execute("SELECT id, status FROM requests").fetchall())
    assert statuses == {"R-1": "open", "R-1.1": "needs_clarification"}
    assert state.request(db, "R-1.1")["unclear"][0]["sku"] == "water_l" and state.request(db, "R-1")["unclear"] == []
    kinds = [(e["type"], e["request_id"]) for e in store.events_after(db, start)]
    assert kinds == [("round_started", None), ("proposal_made", "R-1"), ("request_created", "R-1.1"),
                     ("request_split", "R-1"), ("proposal_approved", "R-1"), ("round_ended", None)]  # fmt: skip


def test_an_unclear_request_answered_while_the_card_is_open_is_a_refusal(db) -> None:
    request(db, "R-1", status="needs_clarification", unclear=("water_l",), tourniquet=6)

    def answered() -> str:  # the sender says how much water: intake opens the request
        items = [{"sku": "tourniquet", "requested": 6, "quote": "q"}, {"sku": "water_l", "requested": 1, "quote": "q"}]
        store.save_request(db, {"id": "R-1", "status": "open", "items": items, "unclear_items": []})
        return "approve"

    operator = Operator(answered, "approve")
    round = play(db, operator, proposal(tourniquet=6), proposal(tourniquet=6))  # the same flight passes now
    refused = events(db, "proposal_refused")[0][1]
    assert (refused["refusal"], refused["attempt"]) == ("not_needs_clarification", 1)
    assert "The store refused this flight (not_needs_clarification" in operator.said[1]
    assert round.state is State.APPROVED and operator.said[-1] == "Approved: flight F-1 created."
    assert events(db, "request_split") == [] and flights(db) == [("F-1", "R-1", "D-1", "approved")]


def test_skip_hides_the_request_and_the_next_proposal_is_attempt_two(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)
    round = play(db, Operator("skip", "approve"), proposal(tourniquet=2), proposal("R-2", "D-2", tourniquet=1))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-2", "D-2", "approved")]
    (_, rejected), (_, approved) = events(db, "proposal_rejected", "proposal_approved")
    assert (rejected["attempt"], rejected["reason_tag"], rejected["reason_text"]) == (1, "skip", "")
    assert rejected["proposal"]["request_id"] == "R-1" and approved["attempt"] == 2
    assert [r["request_id"] for r in state.queue(db)] == []  # R-1 skipped, R-2 fully in flight


def test_hold_takes_the_request_out_of_the_queue(db) -> None:
    request(db, "R-1", tourniquet=2)
    operator = Operator("hold")
    round = play(db, operator, proposal(tourniquet=2))
    assert round.state is State.NOTHING and operator.said[-1] == "Nothing to propose."
    assert state.request(db, "R-1")["held"]
    assert [kind for kind, _ in events(db)][-3:] == ["proposal_rejected", "request_held", "round_ended"]


def test_drone_unavailable_sends_the_drone_to_maintenance(db) -> None:
    request(db, "R-1", tourniquet=2)
    play(db, Operator("drone_unavailable"), proposal(tourniquet=2))
    assert [d["drone_id"] for d in state.drones(db)] == ["D-2", "D-3"]
    assert events(db, "proposal_rejected")[0][1]["reason_tag"] == "drone_unavailable"


def test_a_rejection_stands_when_the_store_will_not_act_on_it(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)
    store.approve_flight(db, "R-2", "D-2", "spool-10km", {"tourniquet": 1})
    operator = Operator("drone_unavailable")
    play(db, operator, proposal(drone="D-2", tourniquet=2))  # D-2 is in the air: shown with the drone check failed
    assert operator.asked == ["Send to Birch-2 with D-2 — 1 checks FAILED: drone"]
    assert "the store changed nothing (drone_busy" in operator.said[1]
    assert len(events(db, "proposal_rejected")) == 1


def test_other_reason_waits_for_the_operators_words_then_goes_on(db) -> None:
    request(db, "R-1", tourniquet=2)
    operator, compose = Operator("other", "approve"), script(proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2))
    round = asyncio.run(dispatch.next_round(db, compose, operator.ask, operator.say))
    assert round.state is State.AWAITING_REASON and operator.said[-1].startswith("Why not?")
    assert events(db, "proposal_rejected", "round_ended") == []
    asyncio.run(dispatch.reason(db, round, "too close to the front", compose, operator.ask, operator.say))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-2", "approved")]
    rejected = events(db, "proposal_rejected")[0][1]
    assert (rejected["reason_tag"], rejected["reason_text"], rejected["attempt"]) == ("other", "too close to the front", 1)


def test_cancel_while_waiting_for_the_reason(db) -> None:
    request(db, "R-1", tourniquet=2)
    operator = Operator("other")
    round = play(db, operator, proposal(tourniquet=2))
    asyncio.run(dispatch.cancel(db, round, operator.say))
    assert round.state is State.CANCELLED and operator.said[-1] == "Round cancelled."
    assert [kind for kind, _ in events(db, *ROUND)] == ["round_started", "proposal_made", "round_ended"]


def test_three_rejections_end_the_round(db) -> None:
    request(db, "R-1", tourniquet=2)
    operator = Operator("skip", "skip", "skip")
    round = play(db, operator, *(proposal(drone=d, tourniquet=2) for d in ("D-1", "D-2", "D-3", "D-1")))
    assert round.state is State.EXHAUSTED and operator.said[-1].startswith("Three proposals rejected")
    assert len(events(db, "proposal_rejected")) == 3 and flights(db) == []
    assert "queue place not in the queue" in operator.said[1]  # skipped at attempt 1, proposed again at attempt 2


@pytest.mark.parametrize("choice", [None, "no-such-option"])
def test_a_cancelled_dialog_changes_nothing(db, choice) -> None:
    request(db, "R-1", tourniquet=2)
    round = play(db, Operator(choice), proposal(tourniquet=2))
    assert round.state is State.CANCELLED and flights(db) == []
    assert events(db, "round_ended")[0][1]["state"] == "cancelled" and events(db, "proposal_rejected") == []


def take_the_drone(db):
    def choose() -> str:  # another flight takes D-1 while the card is on the screen
        store.approve_flight(db, "R-2", "D-1", "spool-10km", {"tourniquet": 1})
        return "approve"

    return choose


def test_a_store_refusal_costs_no_attempt(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)
    operator = Operator(take_the_drone(db), "approve")
    round = play(db, operator, proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2))
    assert "The store refused this flight (drone_not_ready: D-1 is in_flight)" in operator.said[1]
    assert round.state is State.APPROVED and events(db, "proposal_approved")[-1][1]["attempt"] == 1
    assert events(db, "proposal_rejected") == []
    refused = events(db, "proposal_refused")[0][1]
    assert (refused["attempt"], refused["refusal"], refused["proposal"]["drone_id"]) == (1, "drone_not_ready", "D-1")


def test_repeating_what_the_store_refused_fails_the_round_instead_of_looping(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)
    operator = Operator(take_the_drone(db))
    round = play(db, operator, *[proposal(tourniquet=2)] * 5)
    assert round.state is State.FAILED and len(operator.asked) == 1
    assert operator.said[-1].startswith("No usable proposal: ")


@pytest.mark.parametrize(
    ("bad", "said"),
    [
        (proposal(drone="D-9", tourniquet=1), "unknown drone 'D-9'"),
        (proposal("R-9", tourniquet=1), "unknown request 'R-9'"),
        (proposal(gold=1), "unknown items"),
        (proposal(), "positive whole numbers"),
        (proposal(tourniquet=1.5), "positive whole numbers"),
        ({"request_id": "R-1"}, "a proposal is"),
        ("R-1 with D-1", "a proposal is"),
    ],
)
def test_two_unusable_proposals_in_a_row_fail_the_round(db, bad, said: str) -> None:
    request(db, "R-1", tourniquet=2)
    operator = Operator()
    round = play(db, operator, bad, bad, proposal(tourniquet=2))
    assert round.state is State.FAILED and operator.asked == [] and said in operator.said[-1]
    assert [kind for kind, _ in events(db, *ROUND)] == ["round_started", "round_ended"]


def test_a_round_that_fails_on_a_queued_request_names_the_way_out(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, water_l=1)
    operator, bad = Operator(), proposal(drone="D-9", tourniquet=1)
    play(db, operator, bad, bad)
    assert operator.said[-1].endswith("If R-1 keeps failing, /hold R-1 takes it out of the queue.")
    assert dispatch.hold(db, "R-1") == "R-1 is on hold: /release R-1 puts it back in the queue."
    assert [r["request_id"] for r in state.queue(db)] == ["R-2"]
    unknown = proposal("R-9", tourniquet=1)
    play(db, operator, unknown, unknown)
    assert "/hold" not in operator.said[-1]  # not in the queue: a hold would change nothing


def test_one_unusable_proposal_is_forgiven(db) -> None:
    request(db, "R-1", tourniquet=2)
    round = play(db, Operator("approve"), proposal(drone="D-9", tourniquet=2), proposal(tourniquet=2))
    assert round.state is State.APPROVED and round.attempt == 1


def test_a_knowledge_base_this_code_cannot_read_is_an_error_not_the_models_mistake(db) -> None:
    request(db, "R-1", tourniquet=2)
    db.execute("ALTER TABLE drone_types RENAME COLUMN round_trip TO two_way")
    with pytest.raises(IndexError):
        play(db, Operator(), proposal(tourniquet=2), proposal(tourniquet=2))


def test_no_proposals_is_nothing_to_propose(db) -> None:
    operator = Operator()
    assert play(db, operator).state is State.NOTHING and operator.said == ["Nothing to propose."]


def test_proposals_from_a_file(db, tmp_path) -> None:
    request(db, "R-1", tourniquet=2)
    path = tmp_path / "proposals.json"
    path.write_text(json.dumps([proposal(tourniquet=2)]))
    operator = Operator("approve")
    asyncio.run(dispatch.next_round(db, dispatch.scripted(str(path)), operator.ask, operator.say))
    assert flights(db) == [("F-1", "R-1", "D-1", "approved")]


@pytest.mark.parametrize("content", [None, "{not json", "7"])
def test_a_proposal_file_that_cannot_be_read_fails_the_round(db, tmp_path, content) -> None:
    path = tmp_path / "proposals.json"
    if content is not None:
        path.write_text(content)
    operator = Operator()
    round = asyncio.run(dispatch.next_round(db, dispatch.scripted(str(path)), operator.ask, operator.say))
    assert round.state is State.FAILED and "cannot read the proposals" in operator.said[-1]


# Operator commands ----------------------------------------------------------------------------------------------


def test_outcome_lists_and_reports_a_flight(db) -> None:
    request(db, "R-1", tourniquet=2)
    assert dispatch.outcome(db, "") == "No flights to report."
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    assert dispatch.outcome(db, "").startswith("F-1  approved  R-1  D-1  since ")
    reply = dispatch.outcome(db, "F-1 lost fiber break")
    assert reply == "F-1 reported lost by the operator. Request R-1 is open; drone D-1 is lost."
    report = events(db, "flight_report")[0][1]
    assert (report["source"], report["cause"]) == ("operator", "fiber break") and dispatch.outcome(db, "") == "No flights to report."


def test_outcome_delivered_closes_the_request(db) -> None:
    request(db, "R-1", tourniquet=2)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    assert dispatch.outcome(db, "F-1 delivered").endswith("Request R-1 is closed; drone D-1 is ready.")


@pytest.mark.parametrize(
    ("command", "arg", "reason"),
    [
        (dispatch.outcome, "F-9 lost", "unknown_flight"),
        (dispatch.outcome, "F-1 vanished", "bad_outcome"),
        (dispatch.release, "R-9", "unknown_request"),
        (dispatch.hold, "R-9", "unknown_request"),
        (dispatch.drone, "D-1 ready", "no_change"),
        (dispatch.drone, "D-9 ready", "unknown_drone"),
        (dispatch.drone, "D-1 lost", "bad_status"),
    ],
)
def test_the_stores_refusal_reaches_the_caller(db, command, arg: str, reason: str) -> None:
    request(db, "R-1", tourniquet=2)
    with pytest.raises(store.Refused) as refusal:
        command(db, arg)
    assert refusal.value.reason == reason


@pytest.mark.parametrize(("command", "arg"), [(dispatch.outcome, "F-1"), (dispatch.release, ""), (dispatch.hold, ""), (dispatch.drone, "D-1")])
def test_a_command_without_its_arguments_shows_the_usage(db, command, arg: str) -> None:
    assert command(db, arg).startswith("Usage: /")


def test_release_and_drone_undo_the_buttons(db) -> None:
    request(db, "R-1", tourniquet=2)
    play(db, Operator("hold"), proposal(tourniquet=2))
    play(db, Operator("drone_unavailable"), proposal(drone="D-2", tourniquet=2))  # shown with the request check failed
    assert dispatch.release(db, "R-1") == "R-1 is back in the queue."
    assert dispatch.drone(db, "D-2 ready") == "D-2 is now ready."
    assert not state.request(db, "R-1")["held"] and len(state.drones(db)) == 3


def test_release_brings_back_a_skipped_request(db) -> None:
    request(db, "R-1", tourniquet=2)
    play(db, Operator("skip"), proposal(tourniquet=2))
    assert state.queue(db) == [] and state.skipped(db, "R-1")
    assert dispatch.release(db, "R-1") == "R-1 is no longer skipped."
    assert [r["request_id"] for r in state.queue(db)] == ["R-1"] and events(db, "skip_cleared") == [("skip_cleared", {})]
    assert dispatch.release(db, "R-1") == "R-1 is neither held nor skipped: nothing to release."


def test_release_of_a_held_request_also_ends_its_skip(db) -> None:
    request(db, "R-1", tourniquet=2)
    play(db, Operator("skip", "hold"), proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2))
    assert state.request(db, "R-1")["held"] and state.skipped(db, "R-1")
    assert dispatch.release(db, "R-1") == "R-1 is back in the queue."
    assert [r["request_id"] for r in state.queue(db)] == ["R-1"]


def test_a_model_that_cannot_be_asked_ends_the_round_as_failed(db) -> None:
    from agent.numbers import ModelDown

    request(db, "R-1", tourniquet=2)

    async def down(db, round):
        raise ModelDown("Failed to connect to Ollama")

    operator = Operator()
    round = asyncio.run(dispatch.next_round(db, down, operator.ask, operator.say))
    assert round.state is State.FAILED and operator.asked == []
    assert operator.said == ["No usable proposal: the model did not answer: Failed to connect to Ollama"]
    assert [(kind, p.get("state")) for kind, p in events(db, *ROUND)][-1] == ("round_ended", "failed")


# Flight cards, /why, /report ------------------------------------------------------------------------------------


def lose(db, flight: str) -> None:
    dispatch.outcome(db, f"{flight} lost fiber_break")


def test_a_flight_that_ends_gets_one_card(db) -> None:
    request(db, "R-1", tourniquet=2)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    seen = dispatch.last_event(db)
    dispatch.outcome(db, "F-1 delivered")
    cards, seen = dispatch.reports(db, seen)
    assert len(cards) == 1 and "FLIGHT DELIVERED   F-1 → Birch-2 · request R-1 · D-1" in cards[0]
    assert "Dropped:   2 tourniquet of 2 tourniquet" in cards[0] and "R-1 closed" in cards[0]
    assert dispatch.reports(db, seen) == ([], seen)


def test_an_overdue_flight_asks_the_operator_to_confirm(db) -> None:
    request(db, "R-1", tourniquet=2)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    store.start_flight(db, "F-1", 7.4)
    store.mark_overdue(db, "F-1")
    (text,), _ = dispatch.reports(db, 0)
    assert "FLIGHT OVERDUE   F-1" in text and "Confirm:  /outcome F-1 delivered|lost|returned [cause]" in text


def test_the_second_loss_to_one_place_holds_every_request_there(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", tourniquet=1)  # same place, e.g. a repeat message that intake did not merge
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    lose(db, "F-1")
    (first,), seen = dispatch.reports(db, 0)
    assert "FLIGHT LOST" in first and not state.request(db, "R-1")["held"]
    assert "Next:      back in the queue: /next proposes a retry and shows what changed" in first
    store.approve_flight(db, "R-1", "D-2", "spool-10km", {"tourniquet": 2})
    lose(db, "F-2")
    (card, note), seen = dispatch.reports(db, seen)
    assert "Next:      R-1 is on hold: 2 flights lost to its place. The agent will not propose it; /release R-1" in card
    assert note.startswith("R-2 is on hold: 2 flights lost to its place.") and state.queue(db) == []
    assert [p["reason"] for _, p in events(db, "request_held")] == ["agent: 2 flights lost to this place"] * 2
    assert dispatch.release(db, "R-1") == "R-1 is back in the queue."  # the operator's explicit retry
    dispatch.reports(db, 0)  # an older chat that never showed these cards does not undo the release
    assert not state.request(db, "R-1")["held"] and [r["request_id"] for r in state.queue(db)] == ["R-1"]
    operator = Operator("approve")
    play(db, operator, proposal(drone="D-3", tourniquet=2))
    warning = "Warning:   2 flights lost to this place (loss limit reached)\nChanged:   vs F-2 (fiber_break)\n"
    assert warning + "           drone D-2 → D-3\n" in operator.said[0]
    lose(db, "F-3")
    (card,), _ = dispatch.reports(db, seen)
    assert "Next:      R-1 is on hold: 3 flights lost to its place." in card  # a further loss needs a new decision


def test_losses_before_the_session_still_hold(db) -> None:
    request(db, "R-1", tourniquet=4)
    for flight, drone in (("F-1", "D-1"), ("F-2", "D-2")):
        store.approve_flight(db, "R-1", drone, "spool-10km", {"tourniquet": 2})
        lose(db, flight)
    seen = dispatch.last_event(db)  # a new chat: no cards for what ended before
    note = "R-1 is on hold: 2 flights lost to its place. The agent will not propose it; /release R-1 to try anyway."
    assert dispatch.reports(db, seen) == ([note], seen)


def test_an_overdue_card_does_not_take_the_hold_note(db) -> None:
    request(db, "R-1", tourniquet=6)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    lose(db, "F-1")
    seen = dispatch.last_event(db)
    store.approve_flight(db, "R-1", "D-2", "spool-10km", {"tourniquet": 2})
    store.approve_flight(db, "R-1", "D-3", "spool-10km", {"tourniquet": 2})
    store.start_flight(db, "F-2", 7.4)
    store.mark_overdue(db, "F-2")
    lose(db, "F-3")
    (overdue, lost), _ = dispatch.reports(db, seen)
    assert "FLIGHT OVERDUE   F-2" in overdue and "Next:      R-1 is on hold: 2 flights lost to its place." in lost


def test_a_card_says_nothing_is_left_to_plan_while_the_rest_is_in_the_air(db) -> None:
    request(db, "R-1", tourniquet=4)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    store.approve_flight(db, "R-1", "D-2", "spool-10km", {"tourniquet": 2})
    dispatch.outcome(db, "F-1 delivered")
    (card,), _ = dispatch.reports(db, 0)
    assert "still needed: nothing" in card and "Next:" not in card


def test_why_shows_the_items_still_waiting_for_a_quantity(db) -> None:
    request(db, "R-1", status="needs_clarification", unclear=("water_l",), tourniquet=6)
    play(db, Operator("approve"), proposal(tourniquet=6))
    assert '          ? water_l ("some water_l") — How many water_l?' in dispatch.why(db, "R-1.1")
    assert "? water_l" not in dispatch.why(db, "R-1")


def test_why_tells_the_chain_from_the_message_to_the_report(db) -> None:
    inbox = db.execute("INSERT INTO inbox (text, received_at) VALUES ('Birch-2: two tourniquets', '2026-12-05T10:00:00Z')")
    db.commit()
    request(db, "R-1", tourniquet=2)
    store.save_request(db, {"id": "R-1"}, inbox_id=inbox.lastrowid)
    play(db, Operator("approve"), proposal(tourniquet=2))
    lose(db, "F-1")
    text = dispatch.why(db, "F-1")
    assert text.startswith("```\nWHY   request R-1 (asked about flight F-1)")
    for line in [
        f'message   inbox {inbox.lastrowid} at 2026-12-05T10:00:00Z: "Birch-2: two tourniquets"',
        "request   from Birch-2",
        '          2 tourniquet ("q")',
        "proposal, attempt 1: D-1 · spool-10km · 2 tourniquet",
        "[kb/triage.md#urgency-levels",
        "   [kb/fleet.md#drone-types]",
        "operator approved attempt 1 → flight F-1",
        "F-1 lost (fiber_break), dropped: nothing — reported by operator",
    ]:
        assert line in text, line
    assert all(line.startswith(("#", " ", "message", "request", "WHY", "```")) for line in text.splitlines())
    assert [dispatch.why(db, arg) for arg in ("", "R-9", "F-9")] == ["Usage: /why R-12 or /why F-7", "No request R-9.", "No flight F-9."]


def test_report_sums_up_the_shift(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=3)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    store.approve_flight(db, "R-2", "D-2", "spool-10km", {"tourniquet": 3})
    dispatch.outcome(db, "F-1 delivered")
    lose(db, "F-2")
    text = dispatch.report(db)
    for line in [
        "Flights:   1 delivered, 1 lost",
        "Delivered: 2 tourniquet",
        "Lost:      F-2 (fiber_break): 3 tourniquet",
        "Stock:     tourniquet 40 → 35 (lost 3), water_l 10 → 10",
        "Spools:    spool-10km 5 → 3",
        "Drones:    1 lost, 2 ready",
    ]:
        assert line in text, line


# #71: a UI decides the same proposals through store.decide ------------------------------------------------------------


class Away(Operator):
    """An operator who never clicks: the dialog stays open until the agent withdraws it."""

    async def ask(self, title: str):
        self.asked.append(title)
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.said.append("(dialog withdrawn)")
            raise


async def ui(db, *decisions) -> None:
    """The other side: decides each proposal as it opens, the way `python -m store decide` does."""
    for decision in decisions:
        while not (waiting := store.open_proposals(db)):
            await asyncio.sleep(0.01)
        try:
            store.decide(db, waiting[0]["id"], *decision, via="ui")
        except store.Refused:  # the UI gets an error reply; the log has the refusal
            pass


def test_a_decision_from_the_ui_moves_the_open_round_on_without_a_click(db, monkeypatch) -> None:
    monkeypatch.setattr(dispatch, "POLL_SECONDS", 0.01)
    request(db, "R-1", tourniquet=2)
    operator, compose = Away(), script(proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2))

    async def both() -> dispatch.Round:
        decisions = ui(db, ("other", "D-1 is damaged"), ("approve",))
        return (await asyncio.gather(dispatch.next_round(db, compose, operator.ask, operator.say), decisions))[0]

    round = asyncio.run(asyncio.wait_for(both(), 10))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-2", "approved")]
    assert (round.rejected[0]["tag"], round.rejected[0]["text"]) == ("other", "D-1 is damaged")
    log = events(db, *ROUND)
    assert [(kind, payload.get("via")) for kind, payload in log] == [
        ("round_started", "ide"), ("proposal_made", None), ("proposal_rejected", "ui"),
        ("proposal_made", None), ("proposal_approved", "ui"), ("round_ended", None),
    ]  # fmt: skip
    assert log[1][1]["card"] == operator.said[0]  # a UI shows the operator what the IDE chat shows
    assert operator.said[1:3] == ["(dialog withdrawn)", "Decided in the UI: rejected (other: D-1 is damaged)."]
    assert operator.said[-1] == "Decided in the UI: approved, flight F-1 created."


def test_a_click_after_the_other_sides_decision_is_not_recorded(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)

    def late_approve() -> str:  # the UI skips the card, then the IDE operator clicks Approve on it
        store.decide(db, store.open_proposals(db)[0]["id"], "skip", via="ui")
        return "approve"

    operator = Operator(late_approve, "approve")
    round = play(db, operator, proposal(tourniquet=2), proposal("R-2", "D-2", tourniquet=1))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-2", "D-2", "approved")]
    assert "decided on the other side first" in operator.said[1]
    assert operator.said[2] == "Decided in the UI: rejected (skip)."
    (_, rejected), (_, approved) = events(db, "proposal_rejected", "proposal_approved")
    assert (rejected["via"], rejected["attempt"], approved["via"], approved["attempt"]) == ("ui", 1, "ide", 2)
    assert "operator rejected attempt 1 in the UI: skip" in dispatch.why(db, "R-1")
    assert "operator approved attempt 2 → flight F-1" in dispatch.why(db, "R-2")
    assert operator.closed == [False, True]  # the first Approve dialog ends as failed, not left pending


def test_a_dialog_closed_just_after_the_other_sides_approval_does_not_cancel_the_round(db) -> None:
    request(db, "R-1", tourniquet=2)

    def late_cancel() -> None:  # the UI approves, then the IDE dialog is closed (or agent.cli stops waiting)
        store.decide(db, store.open_proposals(db)[0]["id"], "approve", via="ui")

    operator = Operator(late_cancel)
    round = play(db, operator, proposal(tourniquet=2))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-1", "approved")]
    assert events(db, "round_ended")[0][1]["state"] == "approved"
    assert operator.said[-1] == "Decided in the UI: approved, flight F-1 created."


def test_an_approval_from_the_ui_that_the_store_refuses_brings_the_next_proposal(db, monkeypatch) -> None:
    monkeypatch.setattr(dispatch, "POLL_SECONDS", 0.01)
    request(db, "R-1", tourniquet=2)
    store.set_drone_status(db, "D-1", "maintenance")  # the card shows the failed drone check; the UI approves anyway
    operator, compose = Away(), script(proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2))

    async def both() -> dispatch.Round:
        decisions = ui(db, ("approve",), ("approve",))
        return (await asyncio.gather(dispatch.next_round(db, compose, operator.ask, operator.say), decisions))[0]

    round = asyncio.run(asyncio.wait_for(both(), 10))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-2", "approved")]
    refused = "Decided in the UI: The store refused this flight (drone_not_ready: D-1 is maintenance). It costs no attempt."
    assert refused in operator.said and events(db, "proposal_approved")[0][1]["attempt"] == 1
    assert [payload["via"] for _, payload in events(db, "proposal_refused", "proposal_approved")] == ["ui", "ui"]


@pytest.mark.parametrize("finish", ["reason", "cancel"])
def test_an_approval_from_the_ui_stands_while_the_ide_operator_types_a_reason(db, finish) -> None:
    request(db, "R-1", tourniquet=2)
    operator, compose = Operator("other"), script(proposal(tourniquet=2))
    round = asyncio.run(dispatch.next_round(db, compose, operator.ask, operator.say))
    store.decide(db, store.open_proposals(db)[0]["id"], "approve", via="ui")
    if finish == "reason":
        asyncio.run(dispatch.reason(db, round, "too far", compose, operator.ask, operator.say))
    else:
        asyncio.run(dispatch.cancel(db, round, operator.say))
    assert round.state is State.APPROVED and flights(db) == [("F-1", "R-1", "D-1", "approved")]
    assert events(db, "proposal_rejected") == [] and events(db, "round_ended")[0][1]["state"] == "approved"
    assert operator.said[-1] == "Decided in the UI: approved, flight F-1 created."

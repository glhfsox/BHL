"""The round of proposals: transitions, the three-attempt limit and the repeat guard."""

import pytest

from agent.round import MAX_ATTEMPTS, Round, State, proposal_key


def proposal(request: str = "R-12", drone: str = "D-3", **items: int) -> dict:
    return {
        "request_id": request,
        "drone_id": drone,
        "spool_type_id": "spool-10km",
        "items": items or {"tourniquet": 4, "water_l": 2},
    }


def test_approved_on_the_first_attempt() -> None:
    r = Round("1")
    assert r.propose(proposal())
    assert r.state is State.AWAITING_DECISION
    r.approve()
    assert r.state is State.APPROVED and r.ended and r.attempt == 1


@pytest.mark.parametrize("tag", ["skip", "drone_unavailable", "hold"])
def test_button_rejection_starts_the_next_attempt(tag: str) -> None:
    r = Round("1")
    r.propose(proposal())
    r.reject(tag)
    assert (r.state, r.attempt, r.proposal) == (State.COMPOSING, 2, None)
    assert r.rejected == [{"attempt": 1, "proposal": proposal(), "tag": tag, "text": ""}]


def test_other_reason_waits_for_the_operators_words() -> None:
    r = Round("1")
    r.propose(proposal())
    r.reject("other")
    assert r.state is State.AWAITING_REASON and r.attempt == 1
    r.reason("Birch-2 is under fire, wait")
    assert (r.state, r.attempt) == (State.COMPOSING, 2)
    assert r.rejected[0]["text"] == "Birch-2 is under fire, wait"


def test_three_rejections_end_the_round() -> None:
    r = Round("1")
    for n in range(MAX_ATTEMPTS):
        r.propose(proposal(request=f"R-{n}"))
        r.reject("skip")
    assert r.state is State.EXHAUSTED and r.attempt == MAX_ATTEMPTS and len(r.rejected) == MAX_ATTEMPTS


def test_key_ignores_item_order_but_not_the_load() -> None:
    assert proposal_key(proposal(water_l=2, tourniquet=4)) == proposal_key(proposal(tourniquet=4, water_l=2))
    assert proposal_key(proposal(water_l=3, tourniquet=4)) != proposal_key(proposal(tourniquet=4, water_l=2))
    assert proposal_key(proposal(drone="D-1")) != proposal_key(proposal())


def test_a_repeat_is_not_shown_and_two_in_a_row_fail_the_round() -> None:
    r = Round("1")
    r.propose(proposal())
    r.reject("other")
    r.reason("send more water")
    assert not r.propose(proposal(water_l=2, tourniquet=4))  # same load, other order
    assert r.state is State.COMPOSING and "send more water" in r.notes[0]
    assert not r.propose(proposal())
    assert r.state is State.FAILED


def test_a_good_proposal_clears_the_strikes() -> None:
    r = Round("1")
    r.model_failed("no proposal in the model's answer")
    assert r.state is State.COMPOSING
    assert r.propose(proposal())
    r.reject("skip")
    r.model_failed("no proposal in the model's answer")
    assert r.state is State.COMPOSING
    r.model_failed("step limit reached")
    assert r.state is State.FAILED


def test_store_refusal_keeps_the_attempt() -> None:
    r = Round("1")
    r.propose(proposal())
    r.refused("drone D-3 is lost")
    assert (r.state, r.attempt, r.notes, r.rejected) == (State.COMPOSING, 1, ["drone D-3 is lost"], [])


def test_repeating_a_proposal_the_store_refused_is_a_strike() -> None:
    r = Round("1")
    r.propose(proposal())
    r.refused("no stock")
    assert not r.propose(proposal()) and r.strikes == 1
    assert r.propose(proposal(drone="D-4")) and r.attempt == 1
    r.refused("the request was answered meanwhile", remember=False)
    assert r.propose(proposal(drone="D-4"))  # the same flight may pass now: no strike


def test_nothing_to_propose_and_cancel() -> None:
    r = Round("1")
    r.nothing()
    assert r.state is State.NOTHING
    r.cancel()  # an ended round stays as it ended
    assert r.state is State.NOTHING
    r = Round("2")
    r.propose(proposal())
    r.cancel()
    assert r.state is State.CANCELLED


def test_wrong_moment_and_unknown_tag_are_errors() -> None:
    r = Round("1")
    with pytest.raises(ValueError, match="expected awaiting_decision"):
        r.approve()
    r.propose(proposal())
    with pytest.raises(ValueError, match="unknown rejection tag"):
        r.reject("because")
    with pytest.raises(ValueError, match="expected composing"):
        r.propose(proposal())

"""The proposal card: what the operator reads, built from real rows of the test store."""

import pytest
import store
from storekit import TOWER, proposal, request

from agent import state
from agent.card import card, failed


def show(db, p: dict, place: str = "1 of 1") -> str:
    on_hand = {item["sku"]: item["on_hand"] for item in state.stock(db)["items"]}
    return card(state.request(db, p["request_id"]), p, state.check(db, p), on_hand, "1 of 3", place)


def test_a_partial_delivery_that_passes_every_check(db) -> None:
    request(db, "R-1", minutes=14, casualties=2, tourniquet=6, water_l=4)
    assert show(db, proposal(tourniquet=6, water_l=1)).splitlines() == [
        "```",
        "NEXT DELIVERY   request R-1 → Birch-2        attempt 1 of 3 · queue place 1 of 1",
        "Send:      6 tourniquet, 1 water_l   (partial, left for later: 3 water_l)",
        "With:      D-1 · spool-10km · 7.406 km · cargo 1.48 kg",
        "Why:       life_saving +100 · 2 wounded +20 · waiting 14 min +7 = 127"
        + "   [kb/triage.md#urgency-levels, kb/triage.md#casualties, kb/triage.md#waiting]",
        "Checks:    weight 2.38 of 3 kg OK",
        "           battery 14.812 of 19.2 km OK",
        "           fiber 8.887 of 10 km OK",
        "           stock OK",
        "           need OK",
        "           drone OK",
        "           request OK",
        "Sources:   inbox none linked · stock: tourniquet 40 → 34, water_l 10 → 9",
        "```",
    ]


def test_a_sender_cannot_break_out_of_the_card(db) -> None:
    request(db, "R-1", tourniquet=2)
    db.execute("UPDATE requests SET sender = 'x' || char(96, 96, 96, 10) || '**checks OK**'")
    text = show(db, proposal(tourniquet=2))
    assert text.count("`" * 3) == 2 and "request R-1 → x''' **checks OK**  " in text


def test_the_clear_part_of_an_unclear_request_names_what_waits(db) -> None:
    request(db, "R-1", status="needs_clarification", unclear=("water_l",), tourniquet=2)
    db.execute("UPDATE request_unclear_items SET quote = 'some' || char(10) || 'water ```'")
    lines = show(db, proposal(tourniquet=2)).splitlines()
    assert lines[1].startswith("NEXT DELIVERY   request R-1 (clear part) → Birch-2  ")
    assert lines[3] == (
        "Unclear:   water_l \"some water '''\" — ask the sender: How many water_l?   [kb/triage.md#unclear-items]"
    )


def test_everything_that_is_still_needed(db) -> None:
    request(db, "R-1", tourniquet=2)
    assert "Send:      2 tourniquet   (all that is still needed)" in show(db, proposal(tourniquet=2))


def test_failed_checks_say_what_is_wrong(db) -> None:
    request(db, "R-1", tourniquet=2, water_l=4)
    request(db, "R-2", TOWER, tourniquet=1)
    store.approve_flight(db, "R-2", "D-2", "spool-10km", {"tourniquet": 1})
    store.hold_request(db, "R-1", "stale")
    p = proposal(drone="D-2", spool="spool-5km", tourniquet=3, water_l=4)
    text = show(db, p, "not in the queue")
    assert failed(state.check(db, p)) == ["weight", "fiber", "stock", "need", "drone", "request"]
    assert "weight 4.74 of 3 kg FAILED" in text and "fiber 8.887 of 5 km FAILED" in text
    assert "stock FAILED (on hand: 0 spool-5km)" in text
    assert "need FAILED (still needed: 2 tourniquet)" in text
    assert "drone FAILED (in_flight)" in text and "request FAILED (held)" in text


def test_lost_flights_to_the_place_are_a_warning(db) -> None:
    request(db, "R-1", tourniquet=4)
    for drone in ("D-1", "D-2"):
        flight = store.approve_flight(db, "R-1", drone, "spool-10km", {"tourniquet": 4})
        store.report_flight(db, {"flight_id": flight, "outcome": "lost", "cause": "fiber_break"})
    assert "Warning:   2 flights lost to this place (loss limit reached)" in show(db, proposal(drone="D-3", tourniquet=4))


@pytest.mark.parametrize(
    ("retry", "changed"),
    [
        (
            proposal(drone="D-2", water_l=1, tourniquet=2),  # the same load, listed in another order
            ["drone D-1 → D-2", "spool same (spool-10km)", "load same (2 tourniquet, 1 water_l)"],
        ),
        (
            proposal(drone="D-2", spool="spool-5km", tourniquet=1),
            ["drone D-1 → D-2", "spool spool-10km → spool-5km", "load 2 tourniquet, 1 water_l → 1 tourniquet"],
        ),
    ],
)
def test_a_retry_says_what_changed_since_the_last_loss(db, retry: dict, changed: list) -> None:
    request(db, "R-1", tourniquet=4, water_l=2)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2, "water_l": 1})
    store.report_flight(db, {"flight_id": "F-1", "outcome": "lost", "cause": "fiber_break", "at_km": 6.1})
    lines = show(db, retry).splitlines()
    at = lines.index("Warning:   1 flights lost to this place")
    assert lines[at + 1 : at + 5] == ["Changed:   vs F-1 (fiber_break, at 6.1 km)", *("           " + c for c in changed)]


def test_a_request_with_nothing_left_to_send(db) -> None:
    request(db, "R-1", tourniquet=2)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    text = show(db, proposal(drone="D-2", tourniquet=1), "not in the queue")
    assert "Send:      1 tourniquet   (nothing of this request is still needed)" in text
    assert "Why:       nothing of this request is still needed" in text
    assert "need FAILED (still needed: 0 tourniquet)" in text

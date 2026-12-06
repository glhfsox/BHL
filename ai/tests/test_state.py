"""The state tools on the real store (data/store) in a temp file; the knowledge base is data/kb, loaded."""

from datetime import UTC, datetime, timedelta

import pytest
import store
from storekit import NOW, TOWER, TREE_LINE, ago, proposal, request

from agent import state
from agent.numbers import KBError, Unusable


def ids(db, now: datetime = NOW) -> list[str]:
    return [r["request_id"] for r in state.queue(db, now)]


def test_queue_is_ordered_by_score_with_its_terms(db) -> None:
    request(db, "R-1", TOWER, minutes=60, water_l=4)
    request(db, "R-2", minutes=14, casualties=2, tourniquet=6, water_l=4)
    first, second = state.queue(db, NOW)
    assert (first["request_id"], first["score"]["total"], first["distance_km"], first["waiting_min"]) == ("R-2", 127, 7.406, 14)
    assert [t["term"] for t in first["score"]["terms"]] == ["life_saving", "casualties", "waiting_min"]
    assert first["items"][0] == {"sku": "tourniquet", "name": "Tourniquet", "urgency": "life_saving", "points": 100,
                                 "unit": "pcs", "unit_weight_kg": 0.08,
                                 "requested": 6, "delivered": 0, "in_flight": 0, "still_needed": 6}  # fmt: skip
    assert (second["request_id"], second["score"]["total"]) == ("R-1", 60)


def test_equal_scores_keep_the_older_request_first(db) -> None:
    request(db, "R-2", minutes=5, tourniquet=1)
    request(db, "R-1", minutes=5.5, tourniquet=1)
    assert ids(db) == ["R-1", "R-2"]


def test_a_received_time_without_a_zone_is_read_as_utc(db) -> None:
    item = {"sku": "tourniquet", "requested": 1, "quote": "q"}
    store.save_request(
        db, {"id": "R-1", "status": "open", "x_km": 4.2, "y_km": 6.1, "received_at": ago(14)[:-1], "items": [item]}
    )
    assert state.queue(db, NOW)[0]["waiting_min"] == 14


def test_queue_leaves_out_what_cannot_be_proposed(db) -> None:
    request(db, "R-ok", tourniquet=1)
    request(db, "R-unclear", status="needs_clarification", tourniquet=1)
    request(db, "R-nowhere", place=None, tourniquet=1)
    request(db, "R-held", tourniquet=1)
    store.hold_request(db, "R-held", "stale")
    request(db, "R-flying", tourniquet=2)
    store.approve_flight(db, "R-flying", "D-1", "spool-10km", {"tourniquet": 2})
    assert ids(db) == ["R-ok"]


def test_the_clear_part_of_an_unclear_request_is_in_the_queue_scored_by_every_item(db) -> None:
    request(db, "R-1", minutes=14, casualties=2, status="needs_clarification", unclear=("tourniquet",), water_l=4)
    (r,) = state.queue(db, NOW)
    assert (r["request_id"], r["state"]) == ("R-1", "needs_clarification")
    assert r["unclear"] == [{"sku": "tourniquet", "quote": "some tourniquet", "question": "How many tourniquet?"}]
    assert [i["sku"] for i in r["items"]] == ["water_l"]  # the unclear item is never something to load
    assert (r["score"]["terms"][0]["term"], r["score"]["total"]) == ("life_saving", 127)  # kb/triage.md#unclear-items


def _hold(db) -> None:
    store.hold_request(db, "R-1", "stale")


def _skip(db) -> None:
    store.append_event(db, "proposal_rejected", request_id="R-1", payload={"reason_tag": "skip"})


@pytest.mark.parametrize(
    ("place", "unclear", "items", "then"),
    [
        (TREE_LINE, (), {"tourniquet": 2}, None),  # nothing unclear to split off: neither store function takes it
        (None, ("water_l",), {"tourniquet": 2}, None),
        (TREE_LINE, ("water_l",), {}, None),  # nothing clear to send
        (TREE_LINE, ("water_l",), {"tourniquet": 2}, _hold),
        (TREE_LINE, ("water_l",), {"tourniquet": 2}, _skip),
    ],
    ids=["nothing_unclear", "no_place", "nothing_clear", "held", "skipped"],
)
def test_an_unclear_request_stays_out_unless_its_clear_part_can_fly(db, place, unclear, items, then) -> None:
    request(db, "R-1", place, status="needs_clarification", unclear=unclear, **items)
    if then:
        then(db)
    assert ids(db) == []


def test_the_level_is_that_of_what_is_still_to_send(db) -> None:
    request(db, "R-1", tourniquet=2, water_l=4)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    (r,) = state.queue(db, NOW)
    assert (r["state"], r["score"]["terms"][0]["term"], r["score"]["total"]) == ("in_progress", "water_food", 30)


def test_a_skipped_request_is_hidden_for_ten_minutes(db) -> None:
    request(db, "R-1", tourniquet=1)
    store.append_event(db, "proposal_rejected", request_id="R-1", payload={"reason_tag": "skip", "reason_text": ""})
    assert ids(db, datetime.now(UTC)) == []
    assert ids(db, datetime.now(UTC) + timedelta(minutes=11)) == ["R-1"]


def test_a_skipped_request_comes_back_when_intake_changes_it(db) -> None:
    request(db, "R-1", tourniquet=1)
    store.append_event(db, "proposal_rejected", request_id="R-1", payload={"reason_tag": "skip"})
    assert ids(db, datetime.now(UTC)) == []
    store.save_request(db, {"id": "R-1", "casualties": 3})  # a repeat message, most likely within the same second
    assert ids(db, datetime.now(UTC)) == ["R-1"]


def test_another_rejection_does_not_hide_the_request(db) -> None:
    request(db, "R-1", tourniquet=1)
    store.append_event(db, "proposal_rejected", request_id="R-1", payload={"reason_tag": "other", "reason_text": "no"})
    assert ids(db, datetime.now(UTC)) == ["R-1"]


def test_lost_flights_to_the_place_are_flagged_at_the_limit(db) -> None:
    request(db, "R-1", tourniquet=4)
    request(db, "R-2", TOWER, tourniquet=1)
    for drone in ("D-1", "D-2"):
        flight = store.approve_flight(db, "R-1", drone, "spool-10km", {"tourniquet": 4})
        store.report_flight(db, {"flight_id": flight, "outcome": "lost", "cause": "fiber_break"})
    flags = {r["request_id"]: (r["lost_flights"], r["loss_limit_reached"]) for r in state.queue(db, NOW)}
    assert flags == {"R-1": (2, True), "R-2": (0, False)}


def test_drones_and_stock_follow_an_approved_flight(db) -> None:
    request(db, "R-1", tourniquet=4)
    store.approve_flight(db, "R-1", "D-2", "spool-10km", {"tourniquet": 4})
    assert [d["drone_id"] for d in state.drones(db)] == ["D-1", "D-3"]
    assert state.drones(db)[0]["payload_kg"] == 3.0
    stock = state.stock(db)
    assert {i["sku"]: i["on_hand"] for i in stock["items"]} == {"tourniquet": 36, "water_l": 10}
    assert [(s["type_id"], s["on_hand"]) for s in stock["spools"]] == [("spool-10km", 4)]


def failed(result: dict) -> list[str]:
    return [c["check"] for c in result["checks"] if not c["ok"]]


def test_check_of_a_flight_that_fits(db) -> None:
    request(db, "R-1", tourniquet=6, water_l=4)
    result = state.check(db, proposal(tourniquet=6, water_l=1))
    assert (result["distance_km"], result["cargo_kg"], failed(result)) == (7.406, 1.48, [])
    assert [c["check"] for c in result["checks"]] == ["weight", "battery", "fiber", "stock", "need", "drone", "request"]
    assert store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 6, "water_l": 1})  # the store agrees


def test_check_names_what_the_store_would_refuse(db) -> None:
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)
    store.approve_flight(db, "R-2", "D-2", "spool-10km", {"tourniquet": 1})
    result = state.check(db, proposal(drone="D-2", tourniquet=3, water_l=1))
    assert failed(result) == ["need", "drone"]
    assert result["checks"][4]["over"] == {"tourniquet": 2, "water_l": 0}
    assert result["checks"][5]["status"] == "in_flight"


def test_check_names_a_request_that_is_held_or_unclear(db) -> None:
    request(db, "R-1", tourniquet=1)
    request(db, "R-2", status="needs_clarification", tourniquet=1)
    request(db, "R-3", status="needs_clarification", unclear=("water_l",), tourniquet=1)
    store.hold_request(db, "R-1", "stale")
    assert failed(state.check(db, proposal(tourniquet=1))) == ["request"]
    assert failed(state.check(db, proposal("R-2", tourniquet=1))) == ["request"]  # nothing unclear to split off
    assert failed(state.check(db, proposal("R-3", tourniquet=1))) == []  # its clear part can fly


def test_a_missing_kb_param_is_a_kb_error(db) -> None:
    request(db, "R-1", tourniquet=2)
    db.execute("DELETE FROM kb_params WHERE key = 'casualty_points'")
    with pytest.raises(KBError, match="casualty_points"):
        state.queue(db)


def test_check_refuses_an_empty_load(db) -> None:
    request(db, "R-1", tourniquet=1)
    with pytest.raises(ValueError, match="whole numbers"):
        state.check(db, proposal())


def test_check_reports_a_spool_type_that_is_not_in_stock(db) -> None:
    request(db, "R-1", TOWER, tourniquet=1)
    result = state.check(db, proposal(spool="spool-5km", tourniquet=1))
    assert failed(result) == ["stock"] and result["checks"][3]["short"] == {"spool-5km": 0}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"request_id": "R-9"}, "unknown request 'R-9'"),
        ({"request_id": "R-nowhere"}, "no location"),
        ({"drone_id": "D-9"}, "unknown drone 'D-9'"),
        ({"spool_type_id": "spool-99km"}, "unknown spool type"),
        ({"items": {"tourniquet": 1, "gold": 1}}, "unknown items"),
    ],
)
def test_check_tells_the_model_about_an_id_that_does_not_exist(db, change: dict, message: str) -> None:
    request(db, "R-1", tourniquet=1)
    request(db, "R-nowhere", place=None, tourniquet=1)
    with pytest.raises(Unusable, match=message):
        state.check(db, proposal(tourniquet=1) | change)


def _rejected(db, rid: str, text: str, tag: str = "other") -> None:
    payload = {"proposal": proposal(rid, tourniquet=1), "reason_tag": tag, "reason_text": text}
    store.append_event(db, "proposal_rejected", request_id=rid, payload=payload)


def test_fit_takes_the_lightest_spool_that_passes_and_fills_its_room(db) -> None:
    store.seed(db, {"spools": {"spool-5km": 5}})
    request(db, "R-near", TOWER, tourniquet=20, water_l=4)
    request(db, "R-far", water_l=8)
    near = state.fit(db, "R-near", "D-1")  # 4.8 km of fiber: the 5 km spool reaches and leaves 2.5 kg
    assert (near["spool_type_id"], near["items"], near["left"]) == \
        ("spool-5km", {"tourniquet": 20}, {"water_l": 4})
    far = state.fit(db, "R-far", "D-1")  # 8.9 km: only the 10 km spool passes
    assert (far["spool_type_id"], far["items"], far["max_cargo_kg"]) == ("spool-10km", {"water_l": 2}, 2.1)
    assert all(c["ok"] for c in far["result"]["checks"])


def test_fit_takes_a_longer_spool_after_a_fiber_break(db) -> None:
    store.seed(db, {"spools": {"spool-5km": 5}})
    request(db, "R-1", TOWER, tourniquet=4)
    store.approve_flight(db, "R-1", "D-1", "spool-5km", {"tourniquet": 2})
    store.report_flight(db, {"flight_id": "F-1", "outcome": "lost", "cause": "fiber_break", "at_km": 3.0})
    assert state.fit(db, "R-1", "D-2")["spool_type_id"] == "spool-10km"


def test_fit_without_a_passing_spool_shows_the_failed_checks(db) -> None:
    request(db, "R-1", (9.0, 9.0), tourniquet=4)  # 15.3 km of fiber
    row = state.fit(db, "R-1", "D-1")
    assert row["spool_type_id"] == "spool-10km" and not all(c["ok"] for c in row["result"]["checks"])
    with pytest.raises(Unusable):
        state.fit(db, "R-1", "D-9")


def test_history_keeps_the_operators_last_three_reasons_per_request(db) -> None:
    for rid in ("R-1", "R-2", "R-3"):
        request(db, rid, tourniquet=1)
    for n in range(1, 5):
        _rejected(db, "R-1", f"reason {n}")
    _rejected(db, "R-2", "wind from the east")
    _rejected(db, "R-2", "", tag="skip")
    found = state.history(db, ["R-1", "R-2", "R-3"])
    assert [h["text"] for h in found["R-1"]] == ["reason 4", "reason 3", "reason 2"]
    assert found["R-2"] == [{"at": found["R-2"][0]["at"], "text": "wind from the east", "drone_id": "D-1",
                             "items": {"tourniquet": 1}}]  # fmt: skip
    assert found["R-3"] == [] and state.history(db, []) == {}

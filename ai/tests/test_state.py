"""The state tools on the real store (data/store) in a temp file. The KB tables are a stub written after
contracts/data/knowledge-base.md: the KB loader is not in the repo yet."""

from datetime import UTC, datetime, timedelta

import pytest
import store

from agent import state

KB = """
CREATE TABLE urgency_levels (id TEXT PRIMARY KEY, points REAL NOT NULL, description TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE items (sku TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL, unit_weight_kg REAL NOT NULL,
  urgency_level TEXT NOT NULL REFERENCES urgency_levels(id), source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE kb_params (key TEXT PRIMARY KEY, value_num REAL, value_text TEXT, unit TEXT,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE drone_types (type_id TEXT PRIMARY KEY, name TEXT NOT NULL, payload_kg REAL NOT NULL, range_km REAL NOT NULL,
  battery_reserve REAL NOT NULL, round_trip INTEGER NOT NULL, speed_kmh REAL NOT NULL,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE spool_types (type_id TEXT PRIMARY KEY, length_km REAL NOT NULL, weight_kg REAL NOT NULL,
  slack_factor REAL NOT NULL, spent INTEGER NOT NULL, source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
INSERT INTO urgency_levels (id, points, description, kb_ref) VALUES
  ('life_saving', 100, 'stops bleeding', 'kb/triage.md#urgency-levels'),
  ('water_food', 30, 'water and food', 'kb/triage.md#urgency-levels');
INSERT INTO items (sku, name, unit, unit_weight_kg, urgency_level, kb_ref) VALUES
  ('tourniquet', 'Tourniquet', 'pcs', 0.08, 'life_saving', 'kb/catalog.md#medical'),
  ('water_l', 'Drinking water', 'l', 1.0, 'water_food', 'kb/catalog.md#water-food');
INSERT INTO kb_params (key, value_num, value_text, kb_ref) VALUES
  ('casualty_points', 10, NULL, 'kb/triage.md#casualties'), ('casualty_cap', 50, NULL, 'kb/triage.md#casualties'),
  ('waiting_points_per_min', 0.5, NULL, 'kb/triage.md#waiting'), ('waiting_cap', 60, NULL, 'kb/triage.md#waiting'),
  ('score_combine', NULL, 'sum', 'kb/triage.md#combining'), ('request_level', NULL, 'highest_item', 'kb/triage.md#combining'),
  ('tie_break', NULL, 'older_first', 'kb/triage.md#tie-break'), ('loss_limit', 2, NULL, 'kb/operations.md#loss-limit'),
  ('post_x_km', 0, NULL, 'kb/fleet.md#grid'), ('post_y_km', 0, NULL, 'kb/fleet.md#grid'),
  ('distance', NULL, 'straight_line', 'kb/fleet.md#grid');
INSERT INTO drone_types (type_id, name, payload_kg, range_km, battery_reserve, round_trip, speed_kmh, kb_ref) VALUES
  ('fpv-fiber-10', 'Fiber FPV, 10 km class', 3.0, 24, 0.2, 1, 60, 'kb/fleet.md#drone-types');
INSERT INTO spool_types (type_id, length_km, weight_kg, slack_factor, spent, kb_ref) VALUES
  ('spool-5km', 5, 0.5, 1.2, 1, 'kb/fleet.md#spool-types'), ('spool-10km', 10, 0.9, 1.2, 1, 'kb/fleet.md#spool-types');
"""
NOW = datetime.now(UTC)
TREE_LINE, TOWER = (4.2, 6.1), (-2.0, 3.5)


def ago(minutes: float) -> str:
    return (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def request(db, rid: str, place=TREE_LINE, minutes: float = 0, casualties: int = 0, status: str = "open", **items: int):
    x, y = place or (None, None)
    rows = [{"sku": sku, "requested": qty, "quote": "q"} for sku, qty in items.items()]
    store.save_request(
        db,
        {"id": rid, "status": status, "sender": "Birch-2", "x_km": x, "y_km": y, "casualties": casualties,
         "received_at": ago(minutes), "items": rows},
    )  # fmt: skip


@pytest.fixture
def db(tmp_path):
    db = store.connect(tmp_path / "bhl.db")
    db.executescript(KB)
    store.init_db(db)
    fleet = [{"drone_id": d, "type_id": "fpv-fiber-10"} for d in ("D-1", "D-2", "D-3")]
    store.seed(db, {"fleet": fleet, "spools": {"spool-10km": 5}, "stock": {"tourniquet": 40, "water_l": 10}})
    return db


def ids(db, now: datetime = NOW) -> list[str]:
    return [r["request_id"] for r in state.queue(db, now)]


def test_queue_is_ordered_by_score_with_its_terms(db) -> None:
    request(db, "R-1", TOWER, minutes=60, water_l=4)
    request(db, "R-2", minutes=14, casualties=2, tourniquet=6, water_l=4)
    first, second = state.queue(db, NOW)
    assert (first["request_id"], first["score"]["total"], first["distance_km"], first["waiting_min"]) == ("R-2", 127, 7.406, 14)
    assert [t["term"] for t in first["score"]["terms"]] == ["life_saving", "casualties", "waiting_min"]
    assert first["items"][0] == {"sku": "tourniquet", "name": "Tourniquet", "unit": "pcs", "unit_weight_kg": 0.08,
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


def proposal(request_id: str = "R-1", drone: str = "D-1", spool: str = "spool-10km", **items: int) -> dict:
    return {"request_id": request_id, "drone_id": drone, "spool_type_id": spool, "items": items}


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
    store.hold_request(db, "R-1", "stale")
    assert failed(state.check(db, proposal(tourniquet=1))) == ["request"]
    assert failed(state.check(db, proposal("R-2", tourniquet=1))) == ["request"]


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
    with pytest.raises(LookupError, match=message):
        state.check(db, proposal(tourniquet=1) | change)

"""The score and the flight checks, on the example rows of contracts/data/knowledge-base.md."""

import pytest

from agent.numbers import KBError, flight_checks, score


def num(value: float, ref: str = "kb/x.md#y") -> dict:
    return {"value_num": value, "value_text": None, "kb_ref": ref}


def text(value: str) -> dict:
    return {"value_num": None, "value_text": value, "kb_ref": "kb/x.md#y"}


PARAMS = {
    "casualty_points": num(10, "kb/triage.md#casualties"),
    "casualty_cap": num(50),
    "waiting_points_per_min": num(0.5, "kb/triage.md#waiting"),
    "waiting_cap": num(60),
    "score_combine": text("sum"),
    "request_level": text("highest_item"),
    "post_x_km": num(0),
    "post_y_km": num(0),
    "distance": text("straight_line"),
}
LIFE = {"id": "life_saving", "points": 100, "kb_ref": "kb/triage.md#urgency-levels"}
WATER = {"id": "water_food", "points": 30, "kb_ref": "kb/triage.md#urgency-levels"}
DRONE = {
    "type_id": "fpv-fiber-10",
    "payload_kg": 3.0,
    "range_km": 24,
    "battery_reserve": 0.2,
    "round_trip": 1,
    "kb_ref": "kb/fleet.md#drone-types",
}
SPOOL_5 = {"type_id": "spool-5km", "length_km": 5, "weight_kg": 0.5, "slack_factor": 1.2, "kb_ref": "kb/fleet.md#spool-types"}
SPOOL_10 = {**SPOOL_5, "type_id": "spool-10km", "length_km": 10, "weight_kg": 0.9}
ITEMS = {"tourniquet": {"unit_weight_kg": 0.08}, "water_l": {"unit_weight_kg": 1.0}, "bandage": {"unit_weight_kg": 0.1}}
STOCK = {"tourniquet": 40, "water_l": 10, "bandage": 5}


def checks(load: dict, drone: dict = DRONE, spool: dict = SPOOL_10, stock: dict = STOCK, spools: int = 3) -> dict:
    result = flight_checks(4.2, 6.1, load, drone, spool, ITEMS, stock, spools, PARAMS)
    return {c["check"]: c for c in result["checks"]} | {k: v for k, v in result.items() if k != "checks"}


def test_score_of_the_overview_card() -> None:
    result = score([WATER, LIFE], casualties=2, waiting_min=14, params=PARAMS)
    assert result["total"] == 127
    assert [(t["term"], t["points"], t["kb_ref"]) for t in result["terms"]] == [
        ("life_saving", 100, "kb/triage.md#urgency-levels"),
        ("casualties", 20, "kb/triage.md#casualties"),
        ("waiting_min", 7, "kb/triage.md#waiting"),
    ]


def test_score_terms_are_capped() -> None:
    assert score([WATER], casualties=9, waiting_min=200, params=PARAMS)["total"] == 30 + 50 + 60


def test_a_rule_this_code_does_not_know_is_an_error() -> None:
    with pytest.raises(KBError, match="score_combine"):
        score([LIFE], 0, 0, PARAMS | {"score_combine": text("max")})


def test_a_flight_that_fits() -> None:
    c = checks({"tourniquet": 4, "water_l": 1})
    assert (c["distance_km"], c["cargo_kg"]) == (7.406, 1.32)
    assert (c["weight"]["used"], c["weight"]["limit"], c["weight"]["ok"]) == (2.22, 3.0, True)
    assert (c["battery"]["used"], c["battery"]["limit"], c["battery"]["ok"]) == (14.812, 19.2, True)
    assert (c["fiber"]["used"], c["fiber"]["limit"], c["fiber"]["ok"]) == (8.887, 10, True)
    assert c["stock"] == {"check": "stock", "ok": True, "short": {}}
    assert c["fiber"]["kb_ref"] == "kb/fleet.md#spool-types"


@pytest.mark.parametrize(
    ("failed", "kwargs"),
    [
        ("weight", {"load": {"tourniquet": 4, "water_l": 2}}),  # 2.32 kg + 0.9 kg spool on a 3 kg drone
        ("fiber", {"load": {"tourniquet": 4}, "spool": SPOOL_5}),
        ("battery", {"load": {"tourniquet": 4}, "drone": DRONE | {"range_km": 12}}),
        ("stock", {"load": {"tourniquet": 4}, "stock": {"tourniquet": 3}}),
        ("stock", {"load": {"tourniquet": 4}, "spools": 0}),
    ],
)
def test_a_failed_check_is_reported_not_raised(failed: str, kwargs: dict) -> None:
    c = checks(**kwargs)
    assert [name for name in ("weight", "battery", "fiber", "stock") if not c[name]["ok"]] == [failed]


def test_stock_names_what_is_short() -> None:
    assert checks({"tourniquet": 4, "water_l": 2}, stock={"tourniquet": 3}, spools=0)["stock"]["short"] == {
        "tourniquet": 3,
        "water_l": 0,
        "spool-10km": 0,
    }


def test_a_one_way_drone_spends_the_battery_once() -> None:
    assert checks({"tourniquet": 1}, drone=DRONE | {"round_trip": 0})["battery"]["used"] == 7.406


def test_a_load_exactly_at_the_limit_fits() -> None:
    c = checks({"bandage": 3}, drone=DRONE | {"payload_kg": 0.3}, spool=SPOOL_10 | {"weight_kg": 0})
    assert c["weight"]["ok"]  # 3 * 0.1 is 0.30000000000000004 in floats


def test_a_quantity_below_one_is_an_error() -> None:
    with pytest.raises(ValueError, match="positive"):
        checks({"tourniquet": 0})

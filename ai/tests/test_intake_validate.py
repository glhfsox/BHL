"""Validation in code: what the model made up is rejected, what the message lacks becomes a question."""

import json
from pathlib import Path

import pytest

from intake.aliases_stub import ALIASES
from intake.extract import Extraction
from intake.validate import Draft, Failed, quote_number, resolve_sku, validate

FIXTURES = {c["id"]: c for c in json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())}
CLEAR = FIXTURES["clear"]


def run(case: dict, **changes) -> Draft | Failed:
    """Validate a fixture's expected extraction, with top-level fields or the first item's fields changed."""
    data = json.loads(json.dumps(case["expected"]))
    data["items"][0].update(changes.pop("item0", {}))
    data.update(changes)
    return validate(case["text"], Extraction.model_validate(data), ALIASES)


@pytest.mark.parametrize(("quote", "number"), [
    ("six tourniquets", 6), ("6 tourniquets", 6), ("twenty-five rounds", 25), ("twenty five rounds", 25),
    ("a splint", 1), ("an IFAK", 1), ("another tourniquet", 1), ("a dozen bandages", 12), ("two dozen", 24),
    ("a hundred rounds", 100), ("one wounded", 1), ("four litres of water", 4),
    ("some water", None), ("a few bandages", None), ("several tq", None), ("batteries", None),
])
def test_quote_number(quote, number):
    assert quote_number(quote) == number


def test_quote_with_two_numbers_is_an_error():
    with pytest.raises(ValueError):
        quote_number("2 tourniquets and 3 bandages")


@pytest.mark.parametrize(("name", "sku"), [
    ("Tourniquets", "tourniquet"), ("tq", "tourniquet"), ("bandages", "bandage"), ("turnikets", "tourniquet"),
    ("watter", "water_l"), ("litres  of water", "water_l"),
])
def test_resolve_sku(name, sku):
    assert resolve_sku(name, ALIASES) == (sku, None)


def test_unknown_name_gives_a_hint_or_nothing():
    assert resolve_sku("bandaj", ALIASES) == (None, "bandage")
    assert resolve_sku("splint", ALIASES) == (None, None)


def test_clear_message_is_an_open_request():
    result = run(CLEAR)
    assert result == Draft({
        "status": "open", "sender": "Birch-2", "sender_quote": "this is Birch-2",
        "location_note": "near the tree line", "casualties": 2, "casualties_quote": "two wounded",
        "clarification": None,
        "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"},
                  {"sku": "water_l", "requested": 4, "quote": "four litres of water"}],
        "unclear_items": [],
    })


def test_quotes_match_ignoring_case_and_spaces():
    assert isinstance(run(CLEAR, sender_quote="This  is BIRCH-2"), Draft)


@pytest.mark.parametrize(("changes", "error"), [
    ({"item0": {"quote": "seven tourniquets"}}, "not in the message"),
    ({"item0": {"quantity": 7}}, "does not match"),
    ({"item0": {"quantity": None}}, "set quantity"),
    ({"casualties": 3}, "does not match"),
    ({"sender": "Oak-7"}, "not in its quote"),
    ({"location_quote": None}, "needs its quote"),
    ({"item0": {"mode": "add", "mode_quote": None}}, "mode 'add'"),
    ({"item0": {"mode": "add", "mode_quote": "need more"}}, "mode 'add'"),
    ({"item0": {"quantity": None, "quote": "some water"}}, "not in the message"),
    ({"item0": {"name": "tourniquet", "quantity": 4, "quote": "four litres of water"}}, "name is not in its quote"),
])
def test_made_up_fields_are_rejected(changes, error):
    result = run(CLEAR, **changes)
    assert isinstance(result, Failed)
    assert any(error in e for e in result.errors), result.errors


def test_same_item_twice_is_rejected():
    data = json.loads(json.dumps(CLEAR["expected"]))
    data["items"][1].update(name="tourniquet", quote="six tourniquets", quantity=6)
    result = validate(CLEAR["text"], Extraction.model_validate(data), ALIASES)
    assert isinstance(result, Failed) and "listed twice" in result.errors[0]


def test_add_with_its_words_passes():
    result = run(FIXTURES["add_more"])
    assert isinstance(result, Draft)
    assert result.request["items"] == [{"sku": "tourniquet", "requested": 2, "quote": "2 more tourniquets"}]


def test_unknown_item_asks_without_retry():
    result = run(FIXTURES["no_location"])  # "Where are you?" is the location step's question (test_intake_location)
    assert isinstance(result, Draft)
    assert result.request["status"] == "needs_clarification"
    assert result.request["clarification"] == "What is 'splint'?"
    assert result.request["items"] == [{"sku": "bandage", "requested": 3, "quote": "3 bandages"}]


def test_no_quantity_goes_to_unclear_items():
    result = run(FIXTURES["no_quantity"])
    assert isinstance(result, Draft)
    assert result.request["status"] == "needs_clarification"
    assert result.request["items"] == []
    assert result.request["unclear_items"] == [{"sku": "water_l", "quote": "some water", "question": "How many water?"}]
    assert "What is 'batteries'?" in result.request["clarification"]


def test_noisy_message_passes_with_unknown_items():
    result = run(FIXTURES["noisy_grid"])
    assert isinstance(result, Draft)
    assert result.request["location_note"] == "grid 3.5 7.0"
    assert result.request["status"] == "needs_clarification"

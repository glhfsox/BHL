"""Validation in code: what the model made up is dropped and asked about, numbers are read from the quotes."""

import json
from pathlib import Path

import pytest

from intake.aliases_stub import ALIASES
from intake.extract import Extraction
from intake.location import locate
from intake.validate import Draft, quote_in_message, quote_number, resolve_sku, validate

FIXTURES = {c["id"]: c for c in json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())}
CLEAR = FIXTURES["clear"]
LANDMARKS = {"tree line": (4.2, 6.1), "the tree line": (4.2, 6.1), "water tower": (-2.0, 3.5),
             "the water tower": (-2.0, 3.5)}


def run(case: dict, **changes) -> Draft:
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



def test_numbers_inside_an_alias_are_not_counted():
    assert quote_number("8 magazines of 5.56", ("5.56",)) == 8
    with pytest.raises(ValueError):
        quote_number("8 magazines of 5.56")


@pytest.mark.parametrize(("quote", "message", "ok"), [
    ("4 litres of water", "Need water, 4 litres, and tourniquets", True),  # words reordered, filler "of" added
    ("six tourniquets", "tourniquets, six of them", True),
    ("six tourniquets", "Birch-2 ... six ...ourniquets ... over", True),  # a word the radio cut, mended
    ("seven tourniquets", "six tourniquets", False),
    ("some water", "4 litres of water", False),
    ("a tourniquet", "send tourniquets", False),  # "a" states a number: it must be in the message
    ("6 tq", "send 6 tqs", False),  # short words must match exactly
    ("6 tourniquets", "need 2 tourniquets and 6 bandages", False),  # the number of another item
    ("8 litres of water", "change the water to 8 litres", True),
    ("five boxes of ammo", "I need, uh, four, no, five boxes of ammo", True),
    ("...", "anything", False),
])
def test_quote_words_in_the_message(quote, message, ok):
    assert quote_in_message(quote, message) is ok


def test_quote_word_may_be_another_alias_of_the_same_item():
    assert quote_in_message("4 tourniquets", "need 4 tq", ALIASES)
    assert not quote_in_message("4 bandages", "need 4 tq", ALIASES)


@pytest.mark.parametrize(("name", "quote", "kept"), [
    ("tourniquets", "6 tq", "tq"),  # the model expanded the slang word
    ("ammo_556_box", "10 boxes of ammo", "boxes of ammo"),  # the model wrote the sku as the name
])
def test_tidied_name_is_replaced_by_the_quote_words(name, quote, kept):
    aliases = ALIASES | {"boxes of ammo": "ammo_556_box"}
    data = {**CLEAR["expected"], "location": None, "location_quote": None, 
            "x_km": None, "y_km": None, "landmark": None, "offset_km": None, "direction": None,
            "items": [{"name": name, "quantity": int(quote.split()[0]), "mode": "set", "quote": quote,
                       "mode_quote": None}]}
    data |= {"casualties": None, "casualties_quote": None}
    result = validate(f"this is Birch-2, need {quote}", Extraction.model_validate(data), aliases)
    assert isinstance(result, Draft), result
    assert result.request["items"][0]["sku"] == aliases[kept]


def test_a_name_that_is_not_in_the_message_gives_way_to_the_quote_words():
    data = {**CLEAR["expected"], "items": [
        {"name": "bandages", "quantity": 6, "mode": "set", "quote": "six tourniquets", "mode_quote": None}]}
    result = validate(CLEAR["text"], Extraction.model_validate(data), ALIASES)
    assert result.request["items"] == [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}]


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
        "status": "open", "sender": "Birch-2", "sender_quote": "Birch-2",
        "location_note": "near the tree line", "casualties": 2, "casualties_quote": "two wounded",
        "clarification": None,
        "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"},
                  {"sku": "water_l", "requested": 4, "quote": "four litres of water"}],
        "unclear_items": [],
    })


def test_quotes_match_ignoring_case_and_spaces():
    result = run(CLEAR, location="NEAR  the TREE line", casualties_quote="Two  Wounded")
    assert result.request["status"] == "open" and result.request["casualties"] == 2


def test_callsign_matches_without_hyphen():
    text = "birch 2 here at tree line need 6 tourniquets"
    data = {"sender": "Birch-2", "sender_quote": "birch 2 here", "location": "tree line", "location_quote": "tree line",
            "x_km": None, "y_km": None, "landmark": None, "offset_km": None, "direction": None, 
            "casualties": None, "casualties_quote": None,
            "items": [{"name": "tourniquets", "quantity": 6, "mode": "set", "quote": "6 tourniquets", "mode_quote": None}]}
    assert isinstance(validate(text, Extraction.model_validate(data), ALIASES), Draft)


@pytest.mark.parametrize(("changes", "field"), [({"sender": "Oak-7"}, "sender"),
                                                 ({"casualties_quote": "five wounded"}, "casualties_quote")])
def test_a_made_up_callsign_or_wounded_count_is_dropped_and_the_request_still_goes(changes, field):
    result = run(CLEAR, **changes)  # nothing could answer a question about them (#72)
    assert result.request[field] is None and result.request["status"] == "open"
    assert result.request["casualties"] == (2 if field == "sender" else None)


@pytest.mark.parametrize(("changes", "question"), [
    ({"item0": {"name": "splints", "quote": "two splints"}}, "What is 'splints'?"),  # nothing of it is in the message
    ({"item0": {"quote": "seven tourniquets"}}, "How many tourniquets?"),  # the item is there, that number is not
    ({"item0": {"name": "tourniquet", "quote": "four litres of water"}}, "How many tourniquet?"),  # another's number
])
def test_made_up_words_are_dropped_and_asked_about(changes, question):
    result = run(CLEAR, **changes)
    assert result.request["status"] == "needs_clarification"
    assert question in result.request["clarification"], result.request
    assert all(i["requested"] in (6, 4) for i in result.request["items"])


def test_numbers_are_read_from_the_quotes_not_taken_from_the_model():
    result = run(CLEAR, casualties=5, item0={"quantity": 7})
    assert result.request["status"] == "open" and result.request["casualties"] == 2
    assert result.request["items"][0] == {"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}


@pytest.mark.parametrize("mode_quote", [None, "need more"])
def test_add_without_its_words_in_the_message_is_set(mode_quote):
    result = run(CLEAR, item0={"mode": "add", "mode_quote": mode_quote})
    assert result.modes["tourniquet"] == "set" and result.request["status"] == "open"


def test_more_inside_the_item_quote_is_enough_for_add():
    result = run(FIXTURES["add_more"], item0={"mode_quote": None})  # "2 more tourniquets"
    assert result.modes == {"tourniquet": "add"}


@pytest.mark.parametrize("quote", ["half a dozen bandages", "a pair of bandages", "one and a half bandages"])
def test_a_part_or_a_pair_is_asked_not_guessed(quote):
    result = items_of(f"Birch-2 near the tree line, need {quote}", ("bandages", quote))
    assert result.request["items"] == [] and result.request["unclear_items"][0]["question"] == "How many bandages?"


def test_the_text_null_is_an_empty_field():
    result = run(CLEAR, casualties_quote="null", landmark="null")
    assert result.request["status"] == "open" and result.request["casualties"] is None


def test_place_words_that_are_not_in_the_message_are_dropped_and_flagged():
    result = run(CLEAR, location="at the pump house", landmark="pump house")
    assert result.unread_place and result.request["location_note"] is None
    assert not run(CLEAR, location=None, landmark=None).unread_place  # no place at all is not a made-up one


@pytest.mark.parametrize(("said_place", "model_place", "landmark"), [
    ("grid 4.2 6.1", "grid 6.1 4.2", None),  # swapped: would fly to the wrong place
    ("2 klicks east of the tree line", "2 km east of the tree line", "tree line"),  # never the tree line itself
    ("between the water tower and the tree line", "between the water tower and the tree line", "water tower"),
    ("2 km north, 1 km east of the water tower", "2 km north, 1 km east of the water tower", "water tower"),
    ("500 yards north of the water tower", "500 yards north of the water tower", "water tower"),
    ("2 km from the water tower", "2 km from the water tower", "water tower"),
])
def test_a_place_code_cannot_read_for_sure_is_asked_never_guessed(said_place, model_place, landmark):
    data = {**CLEAR["expected"], "location": model_place, "landmark": landmark}
    text = CLEAR["text"].replace("near the tree line", said_place)
    draft = validate(text, Extraction.model_validate(data), ALIASES)
    request = locate(draft.request, draft.extraction, LANDMARKS, None if draft.unread_place else (1.0, 1.0))
    assert request["status"] == "needs_clarification" and request.get("x_km") is None, request


def test_a_tidied_place_falls_back_on_the_landmark_words():
    data = {**CLEAR["expected"], "sender": "ASH-3", "location": "at the water tower", "landmark": "water tower",
            "casualties_quote": None, "items": []}
    result = validate("BASE BASE THIS IS ASH-3 WATER TOWER NEED TEN BANDAGES", Extraction.model_validate(data), ALIASES)
    assert result.request["location_note"] == "water tower" and not result.unread_place


def items_of(text: str, *pairs: tuple[str, str]) -> Draft:
    data = {**CLEAR["expected"], "items": [
        {"name": n, "quantity": None, "mode": "set", "quote": q, "mode_quote": None} for n, q in pairs]}
    return validate(text, Extraction.model_validate(data), ALIASES)


@pytest.mark.parametrize("second", ["2 tq", "two more tq"])  # the second: in the message, or its number not shown
def test_same_item_with_two_counts_asks_how_many(second):
    result = items_of(CLEAR["text"] + " and 2 tq", ("tourniquets", "six tourniquets"), ("tq", second))
    assert result.request["items"] == []
    assert result.request["unclear_items"] == [
        {"sku": "tourniquet", "quote": "six tourniquets", "question": "How many tq?"}]


def test_a_bare_number_is_not_tied_to_the_item_named_after_it():
    result = items_of("Birch-2 near the tree line, bandages 6, tourniquets 2", ("tourniquets", "6"))
    assert result.request["items"] == [] and result.request["unclear_items"][0]["sku"] == "tourniquet"


def test_an_item_the_model_repeated_is_kept_once():
    result = items_of(CLEAR["text"], ("tourniquets", "six tourniquets"), ("tourniquets", "six tourniquets"))
    assert result.request["items"] == [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}]
    assert result.request["status"] == "open"


def test_a_name_next_to_its_quote_is_tied_to_it():
    result = items_of("Birch-2 near the tree line, two wounded, need tourniquets, six of them",
                      ("tourniquets", "six of them"))
    assert result.request["items"] == [{"sku": "tourniquet", "requested": 6, "quote": "six of them"}]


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

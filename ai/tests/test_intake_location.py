"""The location step: numbers read from the place words, then the place resolved to the grid (x east, y north)."""

import json
import math
from pathlib import Path

import pytest

from intake.aliases_stub import ALIASES
from intake.extract import Extraction
from intake.location import WHERE, Place, compass, coordinates_in, locate, numbers, read, resolve
from intake.validate import Draft, validate

FIXTURES = {c["id"]: c for c in json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())}
LANDMARKS = {"tree line": (4.2, 6.1), "the tree line": (4.2, 6.1), "treeline": (4.2, 6.1),
             "water tower": (-2.0, 3.5), "the water tower": (-2.0, 3.5), "tower": (-2.0, 3.5)}  # fmt: skip
EARLIER = (1.0, 1.0)


def place(quote: str | None, **fields) -> Extraction:
    fields = {"x_km": None, "y_km": None, "landmark": None, "offset_km": None, "direction": None, **fields}
    return Extraction(sender="Birch-2", sender_quote="Birch-2", location=quote, location_quote=quote,
                      casualties=None, casualties_quote=None, items=[], **fields)  # fmt: skip


@pytest.mark.parametrize(("quote", "fields", "expected"), [
    ("grid 4.2 6.1", {"x_km": 4.2, "y_km": 6.1}, Place(4.2, 6.1, "message")),
    ("grid 4.2 6.1, east side", {"x_km": 4.2, "y_km": 6.1}, Place(4.2, 6.1, "message")),
    ("grid -2 3.5", {"x_km": -2, "y_km": 3.5}, Place(-2, 3.5, "message")),
    ("y 6.1 x 4.2", {"x_km": 4.2, "y_km": 6.1}, Place(4.2, 6.1, "message")),
    ("at the water tower", {"landmark": "water tower"}, Place(-2.0, 3.5, "landmark")),
    ("by the treeline", {"landmark": "the treeline"}, Place(4.2, 6.1, "landmark")),
    ("near the tree line", {}, Place(4.2, 6.1, "landmark")),  # model left landmark empty: found in the quote
    ("2 km north of the tower", {"landmark": "tower", "offset_km": 2, "direction": "N"}, Place(-2.0, 5.5, "landmark")),
    ("3 km west of the post", {"landmark": "post", "offset_km": 3, "direction": "W"}, Place(-3.0, 0.0, "message")),
    ("1 km north-east of the tree line", {"landmark": "tree line", "offset_km": 1, "direction": "NE"},
     Place(round(4.2 + 1 / math.sqrt(2), 3), round(6.1 + 1 / math.sqrt(2), 3), "landmark")),
])  # fmt: skip
def test_resolve(quote, fields, expected):
    ex = place(quote, **fields)
    assert read(quote) == (ex.x_km, ex.y_km, ex.offset_km, ex.direction)  # code reads what the label says
    assert resolve(ex, LANDMARKS, EARLIER) == expected


def test_unknown_place_asks_and_never_uses_the_last_place():
    assert resolve(place("behind the old barn", landmark="old barn"), LANDMARKS, EARLIER).startswith(
        "Where is 'behind the old barn'?")
    assert resolve(place("behind the old barn"), LANDMARKS, EARLIER).startswith("Where is")


def test_offset_from_a_post_that_is_not_at_zero():
    ex = place("3 km west of the post", landmark="post", offset_km=3, direction="W")
    assert resolve(ex, LANDMARKS, None, post=(1.0, 2.0)) == Place(-2.0, 2.0, "message")


def test_two_landmarks_ask():
    assert resolve(place("between the tower and the tree line"), LANDMARKS, None).startswith("Where is")


@pytest.mark.parametrize("ex", [place(None), place("Base", landmark="Base"), place("the post")])
def test_no_place_uses_the_last_place_else_asks(ex):
    assert resolve(ex, LANDMARKS, EARLIER) == Place(*EARLIER, "last_place")
    assert resolve(ex, LANDMARKS, None) == WHERE


@pytest.mark.parametrize(("quote", "expected"), [
    ("grid -2 3.5", (-2, 3.5, None, None)),  # the sign and the order are the message's, not the model's
    ("300 m west of the post", (None, None, 0.3, "W")),
    ("1.5 kilometres south of the tower", (None, None, 1.5, "S")),
    ("two klicks north-east of the tree line", (None, None, 2, "NE")),
    ("at the water tower", (None, None, None, None)),
    ("north of the tower", (None, None, None, None)),  # no distance: the tower itself, as before
    ("grid 4.2 6.1, east side", (4.2, 6.1, None, None)),
    ("2 km north, 1 km east of the water tower", None),  # never read as grid 2 1
    ("2 km north of hill 203", None),
    ("6.1 north 4.2 east", None),  # the order would be a guess
    ("500 yards north of the tower", None),  # not 500 km
    ("2 north of the tower", None),  # no unit
    ("2 km from the water tower", None),  # no direction: not the tower itself
    ("500 m from the tower's gate", None),  # the s of "tower's" is not south
])
def test_read(quote, expected):
    assert read(quote) == expected


def test_swapped_grid_numbers_are_not_the_message_s_place():
    case = FIXTURES["noisy_grid"]  # "grid 3.5 7.0"
    draft = validate(case["text"], Extraction.model_validate({**case["expected"], "location": "grid 7.0 3.5"}), ALIASES)
    assert draft.unread_place and draft.extraction.x_km is None
    draft = validate(case["text"], Extraction.model_validate(case["expected"]), ALIASES)
    assert (draft.extraction.x_km, draft.extraction.y_km) == (3.5, 7.0)


def test_helpers():
    assert numbers("minus 2 and three") == [-2, 3]
    assert numbers("Birch-2 at grid 1 2") == [2, 1, 2]  # a hyphen inside a word is not a sign
    assert coordinates_in("x 4.2, y 6.1") == (4.2, 6.1)
    assert [compass(q) for q in ("north-east", "south west", "2 km W of", "east")] == ["NE", "SW", "W", "E"]


@pytest.mark.parametrize("case_id", list(FIXTURES))
@pytest.mark.parametrize("last", [EARLIER, None])
def test_an_open_request_always_has_a_place(case_id, last):
    case = FIXTURES[case_id]
    draft = validate(case["text"], Extraction.model_validate(case["expected"]), ALIASES)
    assert isinstance(draft, Draft)
    request = locate(draft.request, draft.extraction, LANDMARKS, last)
    assert request["status"] == "needs_clarification" or request["x_km"] is not None
    assert (request["status"] == "open") == (request["clarification"] is None)


def test_base_is_not_kept_as_the_place_note():
    request = locate({"location_note": "Base", "clarification": None}, place("Base"), LANDMARKS, None)
    assert request["location_note"] is None and request["clarification"] == WHERE
    request = locate({"location_note": "to base", "clarification": None}, place("to base", landmark="base"), LANDMARKS,
                     EARLIER)
    assert request["location_note"] is None and request["location_source"] == "last_place"


def test_where_are_you_comes_first_in_the_question():
    case = FIXTURES["no_location"]
    draft = validate(case["text"], Extraction.model_validate(case["expected"]), ALIASES)
    request = locate(draft.request, draft.extraction, LANDMARKS, None)
    assert request["clarification"] == f"{WHERE} What is 'splint'?"
    assert "x_km" not in request

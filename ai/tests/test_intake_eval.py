"""The T4b eval runner and the prompt variants, with a fake model (no Ollama, no KB loader)."""

import json

from eval.run_intake import FIELDS, run_case, table, variant
from intake import prompt
from intake.aliases_stub import ALIASES
from intake.extract import SCHEMA, SKU_SCHEMA
from intake.prompt import Variant

CATALOG = {"bandage": "Pressure bandage", "tourniquet": "Tourniquet", "water_l": "Drinking water"}
CASE = {"id": "m1", "cat": "mode", "text": "Birch-2 again at the tree line, also need 2 more tourniquets",
        "sender": "Birch-2", "location": "tree line", "casualties": None,
        "items": {"tourniquet": [2, "add"]}, "unknown": 0, "status": "open"}


def reply(name="tourniquets", mode="add", mode_quote="also need 2 more", sku=None, **item):
    entry = {"name": name, "quantity": 2, "mode": mode, "quote": "2 more tourniquets", "mode_quote": mode_quote}
    if sku is not None:
        entry["sku"] = sku
    return json.dumps({"sender": "Birch-2", "sender_quote": "Birch-2 again", "location": "at the tree line",
                       "location_quote": "at the tree line", "x_km": None, "y_km": None, "landmark": "tree line", "offset_km": None, "direction": None, "casualties": None, "casualties_quote": None,
                       "items": [entry | item]})


def chat_of(*replies):
    it = iter(replies)
    return lambda messages, schema: next(it)


def test_variant_names_compose():
    assert variant("baseline") == Variant()
    assert variant("mode_free+few_shot") == Variant(mode="free", few_shot=2)


def test_a_correct_reply_scores_every_field():
    row = run_case(CASE, "baseline", ALIASES, CATALOG, chat_of(reply()))
    assert row["scores"] == {f: True for f in FIELDS} | {"all": True}
    assert row["retries"] == 0 and row["got"]["modes"] == {"tourniquet": "add"}


def test_a_wrong_mode_is_scored_and_a_retry_counted():
    row = run_case(CASE, "baseline", ALIASES, CATALOG, chat_of("not json", reply(mode="set", mode_quote=None)))
    assert row["retries"] == 1
    assert not row["scores"]["mode"] and row["scores"]["quantity"] and not row["scores"]["all"]


def test_failed_scores_nothing_and_keeps_the_errors():
    row = run_case(CASE, "baseline", ALIASES, CATALOG, chat_of(*["not json"] * 3))
    assert not any(row["scores"].values()) and row["errors"]
    assert "| baseline | 1 | 0 |" in table([row])


def test_free_mode_accepts_add_without_cue_words():
    case = dict(CASE, text="Birch-2 again at the tree line, that was not enough, need 2 tourniquets")
    no_cue = reply(mode_quote=None, quote="2 tourniquets")
    assert run_case(case, "baseline", ALIASES, CATALOG, chat_of(no_cue))["got"]["modes"] == {"tourniquet": "set"}
    assert run_case(case, "mode_free", ALIASES, CATALOG, chat_of(no_cue))["scores"]["all"]


def test_sku_both_takes_the_model_sku_only_when_the_name_is_close():
    bandaj = dict(CASE, text="Birch-2 again at the tree line, also need 2 more bandaj", items={"bandage": [2, "add"]})
    good = reply(name="bandaj", sku="bandage", quote="2 more bandaj")
    assert run_case(bandaj, "sku_both", ALIASES, CATALOG, chat_of(good))["scores"]["all"]
    assert run_case(bandaj, "baseline", ALIASES, CATALOG, chat_of(good))["got"]["unknown"] == ["bandaj"]
    tents = dict(CASE, text="Birch-2 again at the tree line, also need 2 more tents", items={}, unknown=1,
                 status="needs_clarification")
    forced = reply(name="tents", sku="tourniquet", quote="2 more tents")
    assert run_case(tents, "sku_both", ALIASES, CATALOG, chat_of(forced))["scores"]["all"]
    assert run_case(tents, "sku_model", ALIASES, CATALOG, chat_of(forced))["got"]["unknown"] == []


def test_prompt_variants():
    base = prompt.messages("hi", SCHEMA, Variant())
    assert [m["role"] for m in base] == ["system", "user"] and json.dumps(SCHEMA) in base[0]["content"]
    assert "tourniquet: Tourniquet" not in base[0]["content"]
    shots = prompt.messages("hi", SKU_SCHEMA, Variant(sku="model", few_shot=2, schema_in_prompt=False), CATALOG)
    assert [m["role"] for m in shots] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert "tourniquet: Tourniquet" in shots[0]["content"] and json.dumps(SKU_SCHEMA) not in shots[0]["content"]
    assert '"sku"' in shots[2]["content"]
    assert '"sku"' not in prompt.messages("hi", SCHEMA, Variant(few_shot=1))[2]["content"]


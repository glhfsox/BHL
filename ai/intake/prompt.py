"""The extraction prompt. Stateless: the model sees one message and never the open request.

`Variant` switches the prompting strategy that `eval/run_intake.py` compares (T4b). `Variant()` is the T4b baseline;
`DEFAULT` is the one in use, chosen by T4b (ai/eval/results.md).
"""

import json
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Variant:
    mode: Literal["cue", "free"] = "cue"  # cue: `add` needs the words that ask for more; free: the model decides
    sku: Literal["code", "model", "both"] = "code"  # who maps the item name to a catalog sku (see validate.pick_sku)
    schema_in_prompt: bool = True  # the JSON schema also in the system prompt, not only in Ollama `format`
    few_shot: int = 0  # worked examples (0–3) as chat turns before the message


DEFAULT = Variant(sku="both", schema_in_prompt=False, few_shot=3)

SYSTEM = """You read one radio message sent to a drone supply post and extract a supply request.
Return only JSON{schema}

Rules:
- Copy words exactly as they are in the message; do not rephrase or correct them. Never guess: a field the message
  does not give is null.
- sender: the callsign of whoever is speaking ("this is Birch-2" gives "Birch-2"), not the post they call.
- location: where the sender is, in their words ("near the tree line", "grid 4.2 6.1", "2 km north of the tower").
  "Base" or "post" as the one the message is sent to is not a location.
- landmark: the named place inside location, without "at", "near" or "by" ("tree line", "tower"; "post" for the
  post). null for a grid reference.
- casualties_quote: the words that give the number of wounded ("three wounded", "2 WIA").
- items: one entry per item asked for. name is the item as written ("tourniquets"). quote is the item with its
  number ("six tourniquets", "a flare gun"); when the message gives no number, neither does the quote ("some water").
{mode}{sku}"""

MODE = {
    "cue": """- mode is "add" only when the message asks for more on top of an earlier request ("also", "more", "another");
  then mode_quote holds those words. Otherwise mode is "set" and mode_quote is null.
""",
    "free": """- mode is "add" when the sender wants this on top of what they asked for before, "set" when the number is the
  total they need now (a first request, a repeat or a correction). mode_quote: the words that show it, or null.
""",
}

SKU = """- sku: the catalog sku the name means, also when the name is misspelled, cut off or a slang word. name still
  holds the words as written in the message, never the sku. Use null when
  no catalog item fits; never force a name onto an item. Catalog (sku: name):
{catalog}
"""

# Worked examples. Their callsign and places are in neither eval set (eval/intake_set.json, data/generator). The
# last one has no callsign and no place: without it the model copies the examples' callsign into such a message.
SHOTS = [
    ("Post, Hazel-4 at the pump house, three wounded, need 4 tourniquets and two bandages", {
        "sender": "Hazel-4", "location": "at the pump house", "landmark": "pump house",
        "casualties_quote": "three wounded",
        "items": [
            {"name": "tourniquets", "quote": "4 tourniquets", "mode": "set", "mode_quote": None, "sku": "tourniquet"},
            {"name": "bandages", "quote": "two bandages", "mode": "set", "mode_quote": None, "sku": "bandage"},
        ]}),
    ("Hazel-4 again, also send 3 more litres of water and a flare gun", {
        "sender": "Hazel-4", "location": None, "landmark": None, "casualties_quote": None,
        "items": [
            {"name": "water", "quote": "3 more litres of water", "mode": "add", "mode_quote": "also send 3 more",
             "sku": "water_l"},
            {"name": "flare gun", "quote": "a flare gun", "mode": "set", "mode_quote": None, "sku": None},
        ]}),
    ("...need six mags [static] one wounded, over", {
        "sender": None, "location": None, "landmark": None, "casualties_quote": "one wounded",
        "items": [{"name": "mags", "quote": "six mags", "mode": "set", "mode_quote": None, "sku": "ammo_556_box"}]}),
]


def messages(text: str, schema: dict, variant: Variant = DEFAULT, catalog: dict[str, str] | None = None) -> list[dict]:
    """The chat turns for one message. `catalog` (sku → name) is needed when the model picks the sku."""
    picks_sku = variant.sku != "code"
    system = SYSTEM.format(
        schema=" that matches this schema:\n" + json.dumps(schema) if variant.schema_in_prompt else " for the request.",
        mode=MODE[variant.mode],
        sku=SKU.format(catalog="\n".join(f"  {s}: {n}" for s, n in (catalog or {}).items())) if picks_sku else "",
    )
    turns = [{"role": "system", "content": system}]
    for shot_text, reply in SHOTS[: variant.few_shot]:
        if not picks_sku:
            reply = {**reply, "items": [{k: v for k, v in i.items() if k != "sku"} for i in reply["items"]]}
        turns += [{"role": "user", "content": shot_text}, {"role": "assistant", "content": json.dumps(reply)}]
    return turns + [{"role": "user", "content": text}]


def retry(reply: str, errors: list[str]) -> list[dict]:
    """The turns to append after a rejected reply: the reply itself, then what is wrong with it."""
    fix = "Your reply has errors. Fix them and reply again with the whole JSON:\n" + "\n".join(f"- {e}" for e in errors)
    return [{"role": "assistant", "content": reply}, {"role": "user", "content": fix}]

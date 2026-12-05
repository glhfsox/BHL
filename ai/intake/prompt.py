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
    few_shot: int = 0  # worked examples (0–2) as chat turns before the message


DEFAULT = Variant(sku="both", schema_in_prompt=False, few_shot=2)

SYSTEM = """You read one radio message sent to a drone supply post and extract a supply request.
Return only JSON{schema}

Rules:
- Extract only what the message says. Never guess. If a field is not in the message, use null.
- Every value comes with a quote: the shortest exact words from the message that support it.
  Copy the words exactly, do not rephrase. For an item, quote only the item and its number ("six tourniquets").
- sender: the callsign of whoever is speaking ("this is Birch-2" gives "Birch-2"), not the post they call.
- location: the place as the sender says it ("near the tree line", "grid 4.2 6.1"). Do not convert it.
  "Base" or "post" as the one the message is sent to is not a location.
- x_km, y_km: only when the message gives coordinates in km from the post ("grid 4.2 6.1", "x 4.2 y 6.1"):
  the first number is x (east), the second is y (north). Otherwise null.
- landmark: the named place, without "at", "near" or "by" ("tree line", "water tower"). Otherwise null.
- offset_km, direction: only for a distance from a place ("2 km north of the tower": offset_km 2, direction "N",
  landmark "tower"). direction is one of N, NE, E, SE, S, SW, W, NW. From the post: landmark "post".
- casualties: the number of wounded, as a number.
- items: one entry per item. name is the item as written ("tourniquets"). quantity is the number as digits;
  "a" or "an" is 1; no number at all is null.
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

# Two worked examples. Callsigns and places are not in the eval set.
SHOTS = [
    ("Post, Maple-5 at the pump house, three wounded, need 4 tourniquets and two bandages", {
        "sender": "Maple-5", "sender_quote": "Maple-5", "location": "at the pump house",
        "location_quote": "at the pump house", "x_km": None, "y_km": None, "landmark": "pump house", "offset_km": None,
        "direction": None, "casualties": 3, "casualties_quote": "three wounded",
        "items": [
            {"name": "tourniquets", "quantity": 4, "mode": "set", "quote": "4 tourniquets", "mode_quote": None,
             "sku": "tourniquet"},
            {"name": "bandages", "quantity": 2, "mode": "set", "quote": "two bandages", "mode_quote": None,
             "sku": "bandage"},
        ]}),
    ("Maple-5 again, also send 3 more litres of water and a flare gun", {
        "sender": "Maple-5", "sender_quote": "Maple-5 again", "location": None, "location_quote": None,
        "x_km": None, "y_km": None, "landmark": None, "offset_km": None, "direction": None,
        "casualties": None, "casualties_quote": None,
        "items": [
            {"name": "water", "quantity": 3, "mode": "add", "quote": "3 more litres of water",
             "mode_quote": "also send 3 more", "sku": "water_l"},
            {"name": "flare gun", "quantity": 1, "mode": "set", "quote": "a flare gun", "mode_quote": None,
             "sku": None},
        ]}),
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

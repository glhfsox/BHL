"""Merge a repeat into the sender's open request (I3): a repeat never inflates demand. Pure functions, no store access.

Which request a message joins is `storage.find_target`'s job. Items already flown to the sender within the window
are dropped first, unless asked with `add` (`drop_flown`). Then, per item of the new message:
- `set` replaces the quantity, `add` adds to it, a new sku is added;
- a quantity for an item we asked about ("How many water?") moves it out of `unclear_items`;
- a vague mention of an item that already has a quantity keeps it; with `add` ("some more water") it asks
  "How many more water?".
The place: a stated place replaces the old one (a place we cannot find asks again); no place keeps the old one.
Questions about the place, the wounded and the unclear items are rebuilt. The others (unknown item, how many more, possible repeat)
stay until the operator clears them: they are kept only as text, so we cannot tell when they are answered.
"""

import re

from intake.validate import WOUNDED

PLACE_QUESTION = re.compile(r"Where (?:are you|is .+?)\? Send grid x y in km\.")
STICKY = re.compile(
    r"What is .+?\?(?: Did you mean .+?\?)?|How many more .+?\?|Possible repeat of \S+ \(\d+ min ago\)\. Confirm\?"
)
PLACE_FIELDS = ("x_km", "y_km", "location_source", "location_note")


def merge(old: dict, new: dict, modes: dict[str, str], place_stated: bool) -> dict:
    """The old request updated by the new message, in the shape `store.save_request` takes (without `id`).

    `old`: the saved request with `items` and `unclear_items`. `new`: the located draft of the new message.
    `modes`: sku → `set` · `add` from the new message. `place_stated`: the new message names a place.
    """
    items = {i["sku"]: dict(i) for i in old.get("items", [])}
    unclear = {u["sku"]: dict(u) for u in old.get("unclear_items", [])}
    more = []
    for item in new.get("items", []):
        sku, before = item["sku"], items.get(item["sku"])
        if before and modes.get(sku) == "add":
            items[sku] = {"sku": sku, "requested": before["requested"] + item["requested"],
                          "quote": f"{before['quote']} + {item['quote']}"}
        else:
            items[sku] = dict(item)
        unclear.pop(sku, None)
    for u in new.get("unclear_items", []):
        if u["sku"] not in items:
            unclear[u["sku"]] = dict(u)
        elif modes.get(u["sku"]) == "add":
            more.append(u["question"].replace("How many ", "How many more ", 1))

    source = new if place_stated else old
    place = {k: source.get(k) for k in PLACE_FIELDS}
    place_question = PLACE_QUESTION.search(source.get("clarification") or "") if place["x_km"] is None else None
    has_casualties = new.get("casualties") is not None
    asked_wounded = any(WOUNDED in (r.get("clarification") or "") for r in (old, new))
    wounded = WOUNDED if asked_wounded and not has_casualties and not old.get("casualties") else None  # the store keeps 0
    questions = [place_question[0] if place_question else None, wounded, *(u["question"] for u in unclear.values()),
                 *sticky(old), *sticky(new), *more]
    clarification = " ".join(dict.fromkeys(q for q in questions if q)) or None
    return {
        **place,
        "status": "needs_clarification" if clarification else "open",
        "clarification": clarification,
        "casualties": new["casualties"] if has_casualties else old.get("casualties"),
        "casualties_quote": new.get("casualties_quote") if has_casualties else old.get("casualties_quote"),
        "items": list(items.values()),
        "unclear_items": list(unclear.values()),
    }


def mark_repeat(new: dict, repeat_of: str, minutes: int) -> dict:
    """A message that may repeat a request already flown: a new request the operator must confirm first."""
    note = f"Possible repeat of {repeat_of} ({minutes} min ago). Confirm?"
    clarification = " ".join(q for q in (note, new.get("clarification")) if q)
    return {**new, "status": "needs_clarification", "clarification": clarification}


def drop_flown(new: dict, flown: set[str], modes: dict[str, str]) -> dict:
    """The new message without the items already flying or flown to this sender within the window: after a split
    (R-12 flown, R-12.1 waits for the water) a repeat of the whole message must not order the flown part again.
    An `add` ("2 more tourniquets") asks for more on purpose and stays."""
    def keep(i):
        return i["sku"] not in flown or modes.get(i["sku"]) == "add"
    return {**new, "items": [i for i in new.get("items", []) if keep(i)],
            "unclear_items": [u for u in new.get("unclear_items", []) if keep(u)]}


def sticky(request: dict) -> list[str]:
    return STICKY.findall(request.get("clarification") or "")

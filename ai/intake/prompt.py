"""The extraction prompt. Stateless: the model sees one message and never the open request."""

import json

SYSTEM = """You read one radio message sent to a drone supply post and extract a supply request.
Return only JSON that matches this schema:
{schema}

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
- mode is "add" only when the message asks for more on top of an earlier request ("also", "more", "another");
  then mode_quote holds those words. Otherwise mode is "set" and mode_quote is null.
"""


def messages(text: str, schema: dict) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM.format(schema=json.dumps(schema))},
        {"role": "user", "content": text},
    ]


def retry(reply: str, errors: list[str]) -> list[dict]:
    """The turns to append after a rejected reply: the reply itself, then what is wrong with it."""
    fix = "Your reply has errors. Fix them and reply again with the whole JSON:\n" + "\n".join(f"- {e}" for e in errors)
    return [{"role": "assistant", "content": reply}, {"role": "user", "content": fix}]

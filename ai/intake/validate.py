"""Validation: check the model's extraction against the message, in code.

Two kinds of problems, handled differently:
- the model got it wrong (a quote not in the message, a number that does not match its quote, `add` without its
  words, an item listed twice) → `Failed` with the errors, so the caller can feed them back and ask again;
- the message lacks something (no quantity, an item we do not know) → a `Draft` in `needs_clarification` with a
  question. Never retried: a retry would push the model to invent the value.

A `Draft` holds the request in the shape `store.save_request` takes (contracts/data/store.md), without its place:
the location step (`intake/location.py`) needs the store's landmarks and the sender's last place, so it runs later on
`Draft.extraction` and asks "Where are you?" if needed. The store adds `id`, the inbox link and the times.
"""

import difflib
import re
from dataclasses import dataclass, field

from text_to_num import alpha2digit

from intake import location
from intake.extract import Extraction, Item

SKU_CUTOFF = 0.8  # difflib ratio to accept a garbled name as an alias ("turnikets" → tourniquets is 0.8)
HINT_CUTOFF = 0.6  # lower ratio: only offered as "Did you mean ...?"
VAGUE = re.compile(r"\b(few|some|several|couple|bunch|lots?|plenty)\b")
ARTICLE = re.compile(r"^(a|an|another)\b")
NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class Draft:
    request: dict
    extraction: Extraction | None = field(default=None, compare=False)


@dataclass
class Failed:
    errors: list[str]


def norm(text: str) -> str:
    """Lower case, runs of spaces collapsed: quotes match the message ignoring case and spacing."""
    return " ".join(text.lower().split())


def quote_number(quote: str) -> float | None:
    """The number a quote states: digits or words ("six", "twenty-five"), "a dozen" = 12, "a/an/another" = 1.

    None when the quote states no exact number ("some water", "a few bandages", "batteries").
    Raises ValueError when it holds more than one number.
    """
    text = norm(quote)
    digits = alpha2digit(text, "en", threshold=0)  # threshold=0: convert "one" too
    digits = re.sub(r"\b(?:a|an)\s+dozen\b", "12", digits)
    digits = re.sub(r"\b(\d+)\s+dozens?\b", lambda m: str(int(m[1]) * 12), digits)
    numbers = NUMBER.findall(digits)
    if len(numbers) > 1:
        raise ValueError(f"quote {quote!r} holds more than one number ({', '.join(numbers)})")
    if numbers:
        return float(numbers[0])
    if VAGUE.search(text) or not ARTICLE.match(text):
        return None
    return 1.0


def resolve_sku(name: str, aliases: dict[str, str]) -> tuple[str | None, str | None]:
    """(sku, None) if the name is a known alias, its singular, or a close spelling; else (None, closest alias or None)."""
    key = norm(name)
    for candidate in (key, key[:-3] + "y" if key.endswith("ies") else None, key[:-2] if key.endswith("es") else None,
                      key[:-1] if key.endswith("s") else None):
        if candidate and candidate in aliases:
            return aliases[candidate], None
    close = difflib.get_close_matches(key, aliases, n=1, cutoff=SKU_CUTOFF)
    if close:
        return aliases[close[0]], None
    hint = difflib.get_close_matches(key, aliases, n=1, cutoff=HINT_CUTOFF)
    return None, hint[0] if hint else None


def validate(text: str, ex: Extraction, aliases: dict[str, str]) -> Draft | Failed:
    message = norm(text)
    errors: list[str] = []

    def check_quote(field: str, quote: str | None, value=None) -> bool:
        if quote is None:
            errors.append(f"{field}: a value needs its quote from the message")
            return False
        if norm(quote) not in message:
            errors.append(f"{field}: quote {quote!r} is not in the message; copy the exact words")
            return False
        if isinstance(value, str) and norm(value) not in norm(quote):
            errors.append(f"{field}: {value!r} is not in its quote {quote!r}")
            return False
        return True

    def check_number(field: str, value: int | None, quote: str) -> float | None:
        """The quote's number, after checking `value` against it. Records an error on a mismatch."""
        try:
            stated = quote_number(quote)
        except ValueError as err:
            errors.append(f"{field}: {err}; quote only the item and its number")
            return None
        if stated is None and value is not None:
            errors.append(f"{field}: quantity {value} but quote {quote!r} states no number; use null")
        elif stated is not None and value is None:
            errors.append(f"{field}: quote {quote!r} states {stated:g}; set quantity to it")
        elif stated is not None and value != stated:
            errors.append(f"{field}: quantity {value} does not match the number in its quote {quote!r} ({stated:g})")
        elif value is not None and value <= 0:
            errors.append(f"{field}: quantity must be positive")
        return stated

    if ex.sender is not None:
        check_quote("sender", ex.sender_quote, ex.sender)
    if ex.location is not None:
        check_quote("location", ex.location_quote, ex.location)
    errors.extend(location.check(ex))
    if ex.casualties is not None and check_quote("casualties", ex.casualties_quote):
        check_number("casualties", ex.casualties, ex.casualties_quote)

    items, unclear, questions, seen = [], [], [], set()
    for item in ex.items:
        field = f"item {item.name!r}"
        if not check_quote(field, item.quote):
            continue
        if not name_in_quote(item.name, item.quote):
            errors.append(f"{field}: the name is not in its quote {item.quote!r}; quote this item and its number")
            continue
        if item.mode == "add" and (item.mode_quote is None or norm(item.mode_quote) not in message):
            errors.append(f"{field}: mode 'add' needs mode_quote with the exact words that ask for more")
        stated = check_number(field, item.quantity, item.quote)
        sku, hint = resolve_sku(item.name, aliases)
        if sku is None:
            questions.append(unknown_question(item, hint))
            continue
        if sku in seen:
            errors.append(f"{field}: the same item is listed twice; give it once with the total")
            continue
        seen.add(sku)
        if stated is None and item.quantity is None:
            question = f"How many {item.name}?"
            unclear.append({"sku": sku, "quote": item.quote, "question": question})
            questions.append(question)
        else:
            items.append({"sku": sku, "requested": item.quantity, "quote": item.quote})

    if errors:
        return Failed(errors)
    request = {
        "status": "needs_clarification" if questions else "open",
        "sender": ex.sender,
        "sender_quote": ex.sender_quote,
        "location_note": ex.location,
        "casualties": ex.casualties,
        "casualties_quote": ex.casualties_quote if ex.casualties is not None else None,
        "clarification": " ".join(questions) or None,
        "items": items,
        "unclear_items": unclear,
    }
    return Draft(request, ex)


def name_in_quote(name: str, quote: str) -> bool:
    """The item name is in its quote, or close to the quote without its number ("radio batteries" ~ "2 radios batteries")."""
    name, quote = norm(name), norm(quote)
    rest = " ".join(w for w in quote.split() if not NUMBER.fullmatch(w))
    return name in quote or difflib.SequenceMatcher(None, name, rest).ratio() >= SKU_CUTOFF


def unknown_question(item: Item, hint: str | None) -> str:
    question = f"What is {item.name!r}?"
    return f"{question} Did you mean {hint}?" if hint else question

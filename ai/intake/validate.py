"""Validation: check the model's words against the message, in code, and read the numbers from them.

Nothing here asks the model again (#80): at temperature 0 a retry mostly returns the same reply and costs a whole
call. Instead:
- an item or a place whose words are not in the message is dropped, and the request goes to `needs_clarification`
  with a question ("What is 'X'?", "How many X?", "Where are you?");
- a callsign or a wounded count whose words are not in the message is dropped without a question: a request with no
  sender or no count is still sent, and nothing could answer such a question (#72);
- every number is read from the quoted words by code (quantity, wounded, grid coordinates, an offset), so no number
  is the model's own; a quote without one exact number gives an unclear item ("How many water?");
- `add` needs its words ("more", "also") in the message, else the item is `set`;
- the message lacks something (no quantity, an item we do not know) → a question, as before.

A `Draft` holds the request in the shape `store.save_request` takes (contracts/data/store.md), without its place:
the location step (`intake/location.py`) needs the store's landmarks and the sender's last place, so it runs later on
`Draft.extraction` and asks "Where are you?" if needed. The store adds `id`, the inbox link and the times.
"""

import difflib
import re
from dataclasses import dataclass, field

from text_to_num import alpha2digit

from intake import location
from intake.extract import Extraction, Item, Reply, ReplyItem
from intake.prompt import DEFAULT, Variant

SKU_CUTOFF = 0.8  # difflib ratio to accept a garbled name as an alias ("turnikets" → tourniquets is 0.8)
HINT_CUTOFF = 0.6  # lower ratio: only offered as "Did you mean ...?"
VAGUE = re.compile(r"\b(few|some|several|couple|bunch|lots?|plenty)\b")
ARTICLE = re.compile(r"^(a|an|another)\b")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
WORD = re.compile(r"[a-z0-9]+(?:[.'-][a-z0-9]+)*")
FILLER = {"of", "the", "to", "and", "for", "with"}  # a quote may add these: "water, 4 litres" → "4 litres of water"
GAP = {"of", "the", "to"}  # words that may lie between a quote's words in the message
COUNT_WORDS = {"a", "an", "another", "more", "dozen", "dozens"}
FUZZY_WORD = 5  # words this long may differ slightly from the message ("...ourniquets" → "tourniquets")
SMALL = FILLER | {"at", "near", "by", "in", "on"}  # the model may add these to a place ("at the water tower")
PART = re.compile(r"\b(half|quarter|pair)\b")  # "half a dozen", "a pair of": not a number this code reads
MORE = re.compile(r"\b(more|another|extra)\b")


@dataclass
class Draft:
    request: dict
    extraction: Extraction | None = field(default=None, compare=False)
    modes: dict[str, str] = field(default_factory=dict, compare=False)  # sku → set/add, for the merge step (T7)
    unknown: list[str] = field(default_factory=list, compare=False)  # item names that match no catalog item
    # The model named a place with words that are not in the message: ask, never fall back on an older place.
    unread_place: bool = field(default=False, compare=False)


@dataclass
class Failed:
    """No draft: the model's reply was not valid JSON for the schema, also after the retries (intake/process.py)."""

    errors: list[str]


def norm(text: str) -> str:
    """Lower case, runs of spaces collapsed: quotes match the message ignoring case and spacing."""
    return " ".join(text.lower().split())


def squash(text: str) -> str:
    """Letters and digits only: "Birch-2" and "birch 2" are the same callsign."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def quote_in_message(quote: str, message: str, aliases: dict[str, str] | None = None, ordered: bool = False) -> bool:
    """The quote's words sit next to each other in the message, in any order ("water, 4 litres" for "4 litres of
    water") or, with `ordered`, in the message's order ("grid 6.1 4.2" is not "grid 4.2 6.1"); only `GAP` words may
    lie between them, so a number cannot move to another item ("2 tourniquets and 6 bandages" never gives
    "6 tourniquets"). Filler words may be added. A quote word matches a message word that is
    the same, a close spelling of a long word (difflib ≥ `SKU_CUTOFF`: "tourniquets" for "...ourniquets"), or
    another alias of the same item ("tourniquets" for "tqs")."""
    msg = WORD.findall(message.lower())
    needed = [w for w in WORD.findall(quote.lower()) if w not in FILLER]
    if not needed:
        return False

    def fits(word: str, said: str) -> bool:
        return (word == said or (aliases is not None and aliases.get(word) is not None
                                 and aliases.get(word) == aliases.get(said))
                or (len(word) >= FUZZY_WORD and difflib.SequenceMatcher(None, word, said).ratio() >= SKU_CUTOFF))

    for i in range(len(msg)):
        for j in range(i + len(needed), min(len(msg), i + len(needed) + 3) + 1):
            free, last = list(range(i, j)), -1
            for word in needed:
                hit = next((k for k in free if k > last and fits(word, msg[k])), None)
                if hit is None:
                    break
                free.remove(hit)
                last = hit if ordered else -1
            else:
                if all(msg[k] in GAP for k in free):
                    return True
    return False


def quote_item(quote: str) -> str:
    """The item words of a quote: without its number and count words ("6 tq" → "tq", "a dozen tqs" → "tqs")."""
    words = [w.strip(",.") for w in alpha2digit(norm(quote), "en", threshold=0).split()]
    words = [w for w in words if w and not NUMBER.fullmatch(w) and w not in COUNT_WORDS]
    while words and words[0] in FILLER:
        words.pop(0)
    while words and words[-1] in FILLER:
        words.pop()
    return " ".join(words)


def quote_number(quote: str, ignore: tuple[str, ...] = ()) -> float | None:
    """The number a quote states: digits or words ("six", "twenty-five"), "a dozen" = 12, "a/an/another" = 1.

    None when the quote states no exact number ("some water", "a few bandages", "batteries").
    Raises ValueError when it holds more than one number. Phrases in `ignore` (catalog aliases with digits, "5.56")
    are not counted.
    """
    text = norm(quote)
    for phrase in ignore:
        text = re.sub(rf"(?<![\w.]){re.escape(phrase)}(?![\w.])", " ", text)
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


def pick_sku(item: ReplyItem, aliases: dict[str, str], variant: Variant) -> tuple[str | None, str | None]:
    """The item's sku, or (None, a hint). Who decides depends on `variant.sku`:
    code: `resolve_sku` on the name; model: the model's sku if it is a catalog sku;
    both: `resolve_sku` first, else the model's sku if the name is at least `HINT_CUTOFF` close to one of its aliases.
    """
    model_sku = getattr(item, "sku", None)
    if variant.sku == "model":
        return (model_sku, None) if model_sku in aliases.values() else (None, None)
    sku, hint = resolve_sku(item.name, aliases)
    if sku is None and variant.sku == "both" and model_sku in aliases.values():
        own = [a for a, s in aliases.items() if s == model_sku]
        if difflib.get_close_matches(norm(item.name), own, n=1, cutoff=HINT_CUTOFF):
            return model_sku, None
    return sku, hint


def said(value: str | None) -> str | None:
    """A field the model filled: None for null, an empty string or the text "null"."""
    return value if value and value.strip().lower() != "null" else None


def validate(text: str, reply: Reply, aliases: dict[str, str], variant: Variant = DEFAULT) -> Draft:
    numbered_aliases = tuple(sorted((a for a in aliases if NUMBER.search(a)), key=len, reverse=True))
    questions: list[str] = []

    def count(quote: str) -> int | None:
        """The one whole positive number a quote states, else None."""
        try:
            stated = None if PART.search(norm(quote)) else quote_number(quote, numbered_aliases)
        except ValueError:
            return None
        return int(stated) if stated and stated > 0 and stated == int(stated) else None

    sender = said(reply.sender)
    if sender and squash(sender) not in squash(text):
        sender = None

    place, landmark = said(reply.location), said(reply.landmark)
    if place and not quote_in_message(place, text, ordered=True):
        # Only small words added ("at the water tower" for "WATER TOWER"): the landmark's own words are the place.
        added = set(WORD.findall(place.lower())) - set(WORD.findall((landmark or "").lower())) - SMALL
        place = landmark if landmark and not added and quote_in_message(landmark, text, ordered=True) else None
    numbers = location.read(place) if place else (None, None, None, None)
    if numbers is None:  # a distance or a direction that code cannot place
        place, numbers = None, (None, None, None, None)
    x_km, y_km, offset_km, direction = numbers
    unread_place = place is None and said(reply.location) is not None
    if not (place and landmark and location.without_the(norm(landmark)) in norm(place)):
        landmark = None

    wounded = said(reply.casualties_quote)
    casualties = count(wounded) if wounded and quote_in_message(wounded, text) else None

    items, unclear, modes, unknown, checked = {}, {}, {}, [], []
    for item in reply.items:
        name, quote = item.name, item.quote
        quoted, named = quote_in_message(quote, text, aliases), quote_in_message(name, text, aliases)
        own = quote_item(quote)  # the quote's own item words: the model may tidy the name ("tq" → "tourniquets")
        meant = {getattr(item, "sku", None), resolve_sku(name, aliases)[0]} - {None}
        same = bool(own) and resolve_sku(own, aliases)[0] in meant
        if quoted and same and not name_in_quote(name, quote):
            name = own
        elif quoted and (name_in_quote(name, quote) or quote_in_message(f"{name} {quote}", text, aliases, True)):
            pass  # the name is in its quote, or right before it ("tourniquets, six of them")
        elif named:
            quote = name  # the item is in the message, its number is not shown: asked below
        elif quoted:
            name = own or quote  # the words are in the message, the name is the model's own
        else:
            questions.append(f"What is {name!r}?")  # nothing of it is in the message: dropped
            continue
        quantity = count(quote)
        cue = item.mode_quote if said(item.mode_quote) and quote_in_message(item.mode_quote, text) else None
        asks_more = cue is not None or MORE.search(norm(quote)) is not None  # "3 more litres of water" says it too
        mode = "add" if item.mode == "add" and (asks_more or variant.mode == "free") else "set"
        checked.append(Item(name=name, quantity=quantity, mode=mode, quote=quote,
                            mode_quote=cue if mode == "add" else None))
        sku, hint = pick_sku(item.model_copy(update={"name": name}), aliases, variant)
        if sku is None:
            unknown.append(name)
            questions.append(unknown_question(name, hint))
            continue
        question = f"How many {name}?"
        if sku in modes:  # named twice: one count is not clear any more, unless the model only repeated itself
            if quote != items.get(sku, unclear.get(sku))["quote"]:
                first = items.pop(sku, None) or unclear[sku]
                unclear[sku] = {"sku": sku, "quote": first["quote"], "question": first.get("question", question)}
                questions.append(unclear[sku]["question"])
            continue
        modes[sku] = mode
        if quantity is None:
            unclear[sku] = {"sku": sku, "quote": quote, "question": question}
            questions.append(question)
        else:
            items[sku] = {"sku": sku, "requested": quantity, "quote": quote}

    request = {
        "status": "needs_clarification" if questions else "open",
        "sender": sender,
        "sender_quote": sender,
        "location_note": place,
        "casualties": casualties,
        "casualties_quote": wounded if casualties is not None else None,
        "clarification": " ".join(dict.fromkeys(questions)) or None,
        "items": list(items.values()),
        "unclear_items": list(unclear.values()),
    }
    extraction = Extraction(
        sender=sender, sender_quote=sender, location=place, location_quote=place, x_km=x_km, y_km=y_km,
        landmark=landmark, offset_km=offset_km, direction=direction, casualties=casualties,
        casualties_quote=request["casualties_quote"], items=checked)
    return Draft(request, extraction, modes, unknown, unread_place)


def name_in_quote(name: str, quote: str) -> bool:
    """The item name is in its quote, or close to the quote without its number ("radio batteries" ~ "2 radios batteries")."""
    name, quote = norm(name), norm(quote)
    rest = " ".join(w for w in quote.split() if not NUMBER.fullmatch(w))
    return name in quote or difflib.SequenceMatcher(None, name, rest).ratio() >= SKU_CUTOFF


def unknown_question(name: str, hint: str | None) -> str:
    question = f"What is {name!r}?"
    return f"{question} Did you mean {hint}?" if hint else question

"""Message generator: radio-style supply requests for the inbox, with the correct extraction as labels.

Contract: contracts/data/inbox.md (writes) and contracts/data/labelled-messages.md (the labelled set). Stdlib only.

    python3 data/generator/gen.py live  [--pace 8] [--jitter 0.5] [--burst-chance 0.1] [--burst-size 6] [--count N]
    python3 data/generator/gen.py burst 15
    python3 data/generator/gen.py dataset [--n 60] [--held-out 0.3] [--out data/generator/labelled_messages.json]

Messages are built from templates, so every label is known exactly: each quote is the exact text of the part
it labels, after noise. The same --seed always gives the same messages.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
DEFAULT_DB = "data/var/bhl.db"
DATASET = HERE / "labelled_messages.json"
KINDS = ("clear", "noisy", "incomplete", "repeat")

# ---------------------------------------------------------------- vocabulary

CALLSIGNS = ["Birch-2", "Oak-7", "Pine-1", "Elm-4", "Ash-3", "Maple-5", "Willow-9", "Cedar-6", "Alder-8", "Rowan-2"]

# (sku or None for an item the catalog does not know, plural name, singular name or None, template).
# The name is the item as written; the template wraps it with the quantity words {q}.
ITEMS = [
    ("tourniquet", "tourniquets", "tourniquet", "{q} {name}"),
    ("tourniquet", "TQs", "TQ", "{q} {name}"),
    ("bandage", "bandages", "bandage", "{q} {name}"),
    ("bandage", "pressure bandages", "pressure bandage", "{q} {name}"),
    ("bandage", "dressings", "dressing", "{q} {name}"),
    ("water_l", "water", None, "{q} litres of {name}"),
    ("water_l", "water", None, "{q} liters of {name}"),
    ("water_l", "drinking water", None, "{q} litres of {name}"),
    ("ammo_556_box", "ammo", None, "{q} boxes of {name}"),
    ("ammo_556_box", "mags", "mag", "{q} {name}"),
    ("ammo_556_box", "magazines", "magazine", "{q} {name}"),
    (None, "batteries", "battery", "{q} {name}"),
    (None, "splints", "splint", "{q} {name}"),
    (None, "fuel", None, "{q} litres of {name}"),
]
VAGUE = ["some", "a few", "more", "several"]

# Places as the sender says them, with the place fields of intake's Extraction (contracts/data/labelled-messages.md):
# (phrase, x_km, y_km, landmark). Known landmarks come from the store seed (tree_line, water_tower); grid
# references and unknown places are there on purpose.
PLACES = [
    ("near the tree line", None, None, "tree line"),
    ("at the tree line", None, None, "tree line"),
    ("by the treeline", None, None, "treeline"),
    ("at the water tower", None, None, "water tower"),
    ("by the tower", None, None, "tower"),
    ("grid 4.2 6.1", 4.2, 6.1, None),
    ("grid 3.5 7.0", 3.5, 7.0, None),
    ("grid 1.8 2.4", 1.8, 2.4, None),
    ("behind the old barn", None, None, "old barn"),
    ("at the crossroads", None, None, "crossroads"),
]
# A distance and a direction from a place: "2 km north of the water tower". (words, landmark label)
OFFSET_FROM = [("the water tower", "water tower"), ("the tree line", "tree line"), ("the tower", "tower"),
               ("the post", "post"), ("the old barn", "old barn")]
DIRECTIONS = [("north", "N"), ("north-east", "NE"), ("east", "E"), ("south-east", "SE"), ("south", "S"),
              ("south-west", "SW"), ("west", "W"), ("north-west", "NW")]
# Landmarks the store knows (its seed's landmark aliases, without "the") plus the post. Any other landmark is a
# place intake cannot resolve, so the request needs clarification.
KNOWN_LANDMARKS = {"tree line", "treeline", "water tower", "tower", "post"}
OFFSET_SHARE = 0.12  # share of placed messages that give an offset instead of a plain place


def _place_part(rng: random.Random) -> Part:
    """A place and its labels: x_km, y_km, landmark, offset_km, direction (as intake's Extraction)."""
    if rng.random() < OFFSET_SHARE:
        km = rng.choice([1, 1.5, 2, 2, 3, 4])
        unit = rng.choice(["km", "km", "kilometres", "klicks"])
        dir_words, direction = rng.choice(DIRECTIONS)
        of_words, landmark = rng.choice(OFFSET_FROM)
        text = f"{km:g} {unit} {dir_words} of {of_words}"
        value = {"x_km": None, "y_km": None, "landmark": landmark, "offset_km": float(km), "direction": direction}
    else:
        text, x, y, landmark = rng.choice(PLACES)
        value = {"x_km": x, "y_km": y, "landmark": landmark, "offset_km": None, "direction": None}
    return Part(text, "location", value)


CASUALTY_WORDS = ["wounded", "injured", "casualties"]
OPENERS = ["Base, this is {s}", "This is {s}", "{s} here", "Base, {s} calling", "{s} to base"]
CLOSERS = ["over", "over.", "out", "", "", "how copy, over"]
NEEDS = ["need", "request", "we need", "send", "requesting"]

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen " \
       "seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(n: int) -> str:
    if n < 20:
        return ONES[n]
    tens, ones = divmod(n, 10)
    return TENS[tens] + (f"-{ONES[ones]}" if ones else "")


# ---------------------------------------------------------------- one message

@dataclass
class Part:
    """A piece of the message and the labels it carries. Every label string is a substring of `text`, and noise
    changes text and labels together, so the quotes stay exact."""
    text: str
    field: str  # sender, location, casualties, item, filler, lead (joined to the next part by a space)
    value: object = None
    item: dict = field(default_factory=dict)

    def apply(self, fn) -> None:
        self.text = fn(self.text)
        if self.field == "item":
            for k in ("name", "quote", "mode_quote"):
                if self.item[k] is not None:
                    self.item[k] = fn(self.item[k])


def _item_part(rng: random.Random, vague: bool = False, add: bool = False, lead: str = "") -> Part:
    """One item: "six tourniquets", "some water", or with add "also need 2 more tourniquets"."""
    sku, plural, singular, template = rng.choice(ITEMS)
    name, n = plural, None
    if vague:
        q = rng.choice(VAGUE)
    else:
        n = rng.choice([1, 2, 2, 3, 4, 4, 5, 6, 6, 8, 10, 12, 15, 20, 25])
        if n == 1 and singular is None:
            n = 2
        if n == 1:
            q, name = rng.choice(["a", "one", "1"]), singular
        else:
            q = number_words(n) if rng.random() < 0.5 else str(n)
        if add:
            q = f"{q} more"
    quote = template.format(q=q, name=name)
    text, mode_quote = quote, None
    if add:
        text = f"also need {quote}"
        mode_quote = text[: text.index(" more") + len(" more")]
    elif lead:
        text = f"{lead} {quote}"
    item = {"name": name, "quantity": n, "mode": "add" if add else "set", "quote": quote, "mode_quote": mode_quote,
            "_sku": sku}
    return Part(text, "item", item=item)


def _typo(rng: random.Random, word: str) -> str:
    """One small spelling error in a word of six letters or more (swap, drop or double a letter)."""
    if len(word) < 6 or not word.isalpha():
        return word
    i = rng.randrange(1, len(word) - 2)
    how = rng.choice(["swap", "drop", "double"])
    if how == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    if how == "drop":
        return word[:i] + word[i + 1:]
    return word[:i] + word[i] + word[i:]


def build(rng: random.Random, kind: str, history: list[dict]) -> dict:
    """One message: {text, kind, expected (intake's extraction), meta}."""
    sender = rng.choice(CALLSIGNS)
    if kind == "repeat" and history:
        sender = rng.choice(history)["sender"]
    parts: list[Part] = []
    noise: list[str] = []

    def add_sender(template=None):
        t = (template or rng.choice(OPENERS)).format(s=sender)
        parts.append(Part(t, "sender", sender))

    if kind == "repeat":
        style = rng.choice(["add", "correct", "place"]) if history else "add"
        add_sender(rng.choice(["{s} again", "{s} here again", "This is {s} again"]))
        if style == "add":
            parts.append(_item_part(rng, add=True))
        elif style == "correct":
            parts.append(_item_part(rng, lead=rng.choice(["correction, make that", "correction, we need"])))
        else:
            parts.append(Part(rng.choice(["we are", "our position is", "we moved, now"]), "lead"))
            parts.append(_place_part(rng))
        noise.append(f"repeat:{style}")
    else:
        add_sender()
        n_items = rng.choice([1, 1, 2, 2, 3])
        if rng.random() < 0.6:
            n, wording = rng.choice([1, 1, 2, 2, 3, 4, 6]), rng.choice(CASUALTY_WORDS)
            words = number_words(n) if rng.random() < 0.7 else str(n)
            parts.append(Part(f"{words} {wording}", "casualties", n))
        parts.append(Part(rng.choice(NEEDS), "lead"))
        vague_at = rng.randrange(n_items) if kind == "incomplete" and rng.random() < 0.5 else -1
        used = set()
        for i in range(n_items):
            for _ in range(10):
                p = _item_part(rng, vague=(i == vague_at))
                if p.item["_sku"] not in used or p.item["_sku"] is None:
                    break
            used.add(p.item["_sku"])
            parts.append(p)
        # A location is left out of every incomplete message without a vague item, and now and then elsewhere.
        drop_place = (kind == "incomplete" and vague_at < 0) or rng.random() < 0.12
        if not drop_place:
            at = rng.choice([1, len(parts)])
            if at == 1 and parts[0].field == "sender" and len(parts) > 1 and parts[1].field == "lead":
                at = 1
            parts.insert(at, _place_part(rng))
        elif kind != "incomplete":
            noise.append("no_location")
    closer = rng.choice(CLOSERS)
    if closer:
        parts.append(Part(closer, "filler"))

    if kind == "noisy":
        _add_noise(rng, parts, noise)
    elif rng.random() < 0.15:  # light noise anywhere: typed in lower case
        noise.append("lower")
        _lower(parts)

    text, expected = _render(rng, parts, kind == "noisy")
    if not text.strip():
        return build(rng, kind, history)
    msg = {"text": text, "kind": kind, "expected": expected,
           "meta": {"skus": [i.pop("_sku") for i in expected["items"]], "noise": noise}}
    # A repeat updates an earlier request, so what it becomes depends on that request: no expected status.
    msg["meta"]["status"] = None if kind == "repeat" else status(expected, msg["meta"]["skus"])
    history.append({"sender": sender})
    return msg


def _add_noise(rng: random.Random, parts: list[Part], noise: list[str]) -> None:
    """Radio noise: a lost part, a misspelt item, lower case. Static and a cut start are added by _render."""
    droppable = [p for p in parts if p.field in ("location", "casualties", "sender")]
    if droppable and rng.random() < 0.35:
        lost = rng.choice(droppable)
        parts.remove(lost)
        noise.append(f"lost_{lost.field}")
    items = [p for p in parts if p.field == "item"]
    if items and rng.random() < 0.5:
        p = rng.choice(items)
        word = p.item["name"].split()[-1]
        typo = _typo(rng, word)
        if typo != word:
            p.apply(lambda t, w=word, y=typo: re.sub(rf"\b{re.escape(w)}\b", y, t))
            noise.append("typo")
    if rng.random() < 0.5:
        _lower(parts)
        noise.append("lower")


def _lower(parts: list[Part]) -> None:
    """Lower case everything but the call sign, which stays as the sender says it."""
    for p in parts:
        if p.field != "sender":
            p.apply(str.lower)
        else:
            callsign = p.value
            p.text = p.text.lower().replace(callsign.lower(), callsign)


def _render(rng: random.Random, parts: list[Part], noisy: bool) -> tuple[str, dict]:
    expected = {"sender": None, "sender_quote": None, "location": None, "location_quote": None,
                "x_km": None, "y_km": None, "landmark": None, "offset_km": None, "direction": None,
                "casualties": None, "casualties_quote": None, "items": []}
    seps = [" ... ", " .. ", " [static] ", " ... uh ... ", ", "] if noisy else [", "]
    text = ""
    for i, p in enumerate(parts):
        if i and parts[i - 1].field == "lead":
            text += " "
        elif i:
            both_items = p.field == "item" and parts[i - 1].field == "item"
            text += rng.choice([", ", " and "]) if both_items and not noisy else rng.choice(seps)
        text += p.text
        if p.field == "sender":
            expected["sender"], expected["sender_quote"] = p.value, p.text
        elif p.field == "location":
            expected["location"] = expected["location_quote"] = p.text
            expected.update(p.value)
        elif p.field == "casualties":
            expected["casualties"], expected["casualties_quote"] = p.value, p.text
        elif p.field == "item":
            expected["items"].append(dict(p.item))
    if noisy and rng.random() < 0.5:
        text = "..." + text  # the start of the transmission was cut
    return text, expected


def status(expected: dict, skus: list) -> str:
    """What intake should make of it: needs_clarification when the place is missing or unknown, or a quantity or
    an item is unclear."""
    unknown_place = expected["landmark"] is not None and expected["landmark"] not in KNOWN_LANDMARKS
    if expected["location"] is None or unknown_place or any(i["quantity"] is None for i in expected["items"]) or None in skus:
        return "needs_clarification"
    return "open"


def generate(seed: int, n: int, kinds=KINDS, weights=(4, 3, 2, 1)) -> list[dict]:
    rng, history = random.Random(seed), []
    return [build(rng, rng.choices(kinds, weights)[0], history) for _ in range(n)]


# ---------------------------------------------------------------- outputs

def dataset(seed: int = 7, n: int = 60, held_out: float = 0.3) -> list[dict]:
    """The labelled set (G2): ids, a fixed held-out part, every kind present."""
    msgs = generate(seed, n, weights=(4, 3, 2, 2))
    held, rng = set(), random.Random(seed + 1)
    for kind in KINDS:  # stratified: the held-out part has every kind in about the same share
        ids = [i for i, m in enumerate(msgs) if m["kind"] == kind]
        rng.shuffle(ids)
        held.update(ids[: max(1, round(len(ids) * held_out))] if ids else [])
    return [{"id": f"m{i + 1:03d}", "text": m["text"], "expected": m["expected"],
             "meta": {"kind": m["kind"], "split": "held_out" if i in held else "train", **m["meta"]}}
            for i, m in enumerate(msgs)]


def connect(path=None) -> sqlite3.Connection:
    path = Path(path or os.environ.get("BHL_DB_PATH") or DEFAULT_DB)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.exists():
        raise SystemExit(f"gen: {path} does not exist: run python3 data/kb/load_kb.py first")
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'inbox'").fetchone():
        raise SystemExit("gen: no inbox table: run python3 data/kb/load_kb.py first")
    return conn


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def insert(conn: sqlite3.Connection, msg: dict, at: str | None = None) -> int:
    cur = conn.execute("INSERT INTO inbox (text, kind, received_at) VALUES (?, ?, ?)",
                       (msg["text"], msg["kind"], at or now_utc()))
    return cur.lastrowid


def live(conn, seed: int, pace: float, jitter: float, burst_chance: float, burst_size: int, count: int | None,
         sleep=time.sleep, out=print) -> int:
    """One message every `pace` seconds (± jitter); now and then a burst of several at once."""
    rng, history, sent = random.Random(seed), [], 0
    while count is None or sent < count:
        batch = burst_size if rng.random() < burst_chance else 1
        if count is not None:
            batch = min(batch, count - sent)
        for _ in range(batch):
            msg = build(rng, rng.choices(KINDS, (4, 3, 2, 1))[0], history)
            out(f"inbox {insert(conn, msg)} [{msg['kind']}] {msg['text']}")
            sent += 1
        if count is None or sent < count:
            sleep(max(0.0, pace * (1 + rng.uniform(-jitter, jitter))))
    return sent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Radio-style messages for the inbox, and the labelled set.")
    ap.add_argument("--db", help=f"database (default: $BHL_DB_PATH or {DEFAULT_DB})")
    ap.add_argument("--seed", type=int, default=None, help="same seed, same messages (default: random)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    lv = sub.add_parser("live", help="a steady stream into inbox, with occasional bursts")
    lv.add_argument("--pace", type=float, default=8.0, help="seconds between messages")
    lv.add_argument("--jitter", type=float, default=0.5, help="± share of the pace")
    lv.add_argument("--burst-chance", type=float, default=0.1, help="chance that a tick sends a burst")
    lv.add_argument("--burst-size", type=int, default=6)
    lv.add_argument("--count", type=int, help="stop after this many messages (default: run until Ctrl-C)")
    bu = sub.add_parser("burst", help="many messages at once: requests faster than drones can fly")
    bu.add_argument("n", type=int, nargs="?", default=15)
    ds = sub.add_parser("dataset", help="write the labelled set (G2)")
    ds.add_argument("--n", type=int, default=60)
    ds.add_argument("--held-out", type=float, default=0.3)
    ds.add_argument("--out", default=str(DATASET))
    args = ap.parse_args(argv)
    seed = args.seed if args.seed is not None else random.randrange(1 << 30)

    if args.cmd == "dataset":
        data = dataset(args.seed if args.seed is not None else 7, args.n, args.held_out)
        Path(args.out).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        held = sum(d["meta"]["split"] == "held_out" for d in data)
        print(f"gen: {len(data)} labelled messages ({held} held out) → {args.out}")
        return 0
    conn = connect(args.db)
    if args.cmd == "burst":
        rng, history, at = random.Random(seed), [], now_utc()
        for _ in range(args.n):
            msg = build(rng, rng.choices(KINDS, (4, 3, 2, 1))[0], history)
            print(f"inbox {insert(conn, msg, at)} [{msg['kind']}] {msg['text']}")
        return 0
    try:
        live(conn, seed, args.pace, args.jitter, args.burst_chance, args.burst_size, args.count)
    except KeyboardInterrupt:
        print("gen: stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())

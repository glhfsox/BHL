import difflib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
GEN_DIR = HERE.parent
sys.path.insert(0, str(GEN_DIR))
sys.path.insert(0, str(GEN_DIR.parent / "kb"))

import gen  # noqa: E402
import load_kb  # noqa: E402

WORDS = {w: i for i, w in enumerate(gen.ONES)} | {w: i * 10 for i, w in enumerate(gen.TENS) if w != "_"}


def quote_number(quote: str):
    """The number a quote states, the way a reader would: digits, words, "a"/"one" = 1, none for vague words."""
    text = quote.lower()
    m = re.search(r"\d+", text)
    if m:
        return int(m.group())
    for token in re.findall(r"[a-z]+(?:-[a-z]+)?", text):
        if "-" in token and all(t in WORDS for t in token.split("-")):
            return sum(WORDS[t] for t in token.split("-"))
        if token in WORDS:
            return WORDS[token]
    if re.search(r"\b(few|some|several|more)\b", text):
        return None
    if text.startswith(("a ", "an ")):
        return 1
    return None


class TestMessages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.msgs = gen.generate(seed=11, n=400)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "bhl.db"
        load_kb.load(cls.db_path)
        conn = load_kb.connect(cls.db_path)
        cls.aliases = dict(conn.execute("SELECT alias, sku FROM item_aliases"))
        conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_quote_is_exact_text_of_the_message(self):
        for m in self.msgs:
            text, e = m["text"], m["expected"]
            for k in ("sender_quote", "location_quote", "casualties_quote"):
                if e[k] is not None:
                    self.assertIn(e[k], text, (k, text))
            self.assertEqual(e["location"], e["location_quote"])
            if e["sender"]:
                self.assertIn(e["sender"], e["sender_quote"])
            for item in e["items"]:
                self.assertIn(item["quote"], text)
                self.assertIn(item["name"], item["quote"])
                if item["mode_quote"]:
                    self.assertIn(item["mode_quote"], text)
                    self.assertEqual(item["mode"], "add")

    def test_place_fields_match_their_quote(self):  # the checks intake's location step makes (ai/intake/location.py)
        offsets = 0
        for m in self.msgs:
            e = m["expected"]
            fields = [e[k] for k in ("x_km", "y_km", "landmark", "offset_km", "direction")]
            if e["location"] is None:
                self.assertEqual(fields, [None] * 5)
                continue
            quote = e["location_quote"].lower()
            nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", quote)]
            self.assertTrue((e["x_km"] is None) == (e["y_km"] is None) and (e["offset_km"] is None) == (e["direction"] is None))
            if e["x_km"] is not None:
                self.assertEqual(nums, [e["x_km"], e["y_km"]], quote)
                self.assertIsNone(e["landmark"])
            else:
                self.assertIsNotNone(e["landmark"], quote)
                self.assertIn(e["landmark"], quote)
            if e["offset_km"] is not None:
                offsets += 1
                self.assertEqual(nums, [e["offset_km"]], quote)
                words = dict((code, word) for word, code in gen.DIRECTIONS)
                self.assertIn(f" {words[e['direction']]} of ", f" {quote} ")
        self.assertGreater(offsets, 5)

    def test_known_landmarks_are_the_stores(self):
        seed = json.loads((GEN_DIR.parent / "store" / "seed" / "demo.json").read_text())
        aliases = {a.lower().removeprefix("the ") for lm in seed["landmarks"] for a in lm["aliases"]}
        self.assertEqual(gen.KNOWN_LANDMARKS - {"post"}, aliases & gen.KNOWN_LANDMARKS)
        self.assertTrue(gen.KNOWN_LANDMARKS - {"post"} <= aliases)

    def test_unknown_place_needs_clarification(self):
        for m in self.msgs:
            lm = m["expected"]["landmark"]
            if m["kind"] != "repeat" and lm is not None and lm not in gen.KNOWN_LANDMARKS:
                self.assertEqual(m["meta"]["status"], "needs_clarification", m["text"])

    def test_numbers_match_their_quotes(self):
        for m in self.msgs:
            e = m["expected"]
            if e["casualties"] is not None:
                self.assertEqual(quote_number(e["casualties_quote"]), e["casualties"], m["text"])
            for item in e["items"]:
                self.assertEqual(quote_number(item["quote"]), item["quantity"], item["quote"])

    def test_known_items_resolve_to_their_sku(self):
        for m in self.msgs:
            for item, sku in zip(m["expected"]["items"], m["meta"]["skus"]):
                if sku is None:
                    self.assertNotIn(item["name"].lower(), self.aliases)
                    continue
                name = item["name"].lower()
                if "typo" in m["meta"]["noise"] and name not in self.aliases:
                    best = max(difflib.SequenceMatcher(None, name, a).ratio()
                               for a, s in self.aliases.items() if s == sku)
                    self.assertGreaterEqual(best, 0.8, name)  # close enough for intake's fuzzy match
                else:
                    self.assertEqual(self.aliases.get(name), sku, name)

    def test_kinds_and_rough_edges_all_occur(self):
        kinds = {m["kind"] for m in self.msgs}
        self.assertEqual(kinds, set(gen.KINDS))
        noise = {n for m in self.msgs for n in m["meta"]["noise"]}
        for n in ("no_location", "typo", "lower", "lost_location", "lost_sender", "lost_casualties"):
            self.assertIn(n, noise)
        unplaced = [m for m in self.msgs if m["kind"] in ("clear", "noisy") and m["expected"]["location"] is None]
        self.assertTrue(unplaced, "some well-formed messages come without a place")
        self.assertTrue(any(None in m["meta"]["skus"] for m in self.msgs), "unknown items occur")
        self.assertTrue(any(i["quantity"] is None for m in self.msgs for i in m["expected"]["items"]))

    def test_incomplete_messages_need_clarification(self):
        for m in self.msgs:
            if m["kind"] == "incomplete":
                self.assertEqual(m["meta"]["status"], "needs_clarification", m["text"])
            if m["kind"] == "repeat":
                self.assertIsNone(m["meta"]["status"])

    def test_same_seed_same_messages(self):
        self.assertEqual(gen.generate(seed=11, n=50), self.msgs[:50])
        self.assertNotEqual(gen.generate(seed=12, n=50), self.msgs[:50])


class TestDataset(unittest.TestCase):
    def test_committed_set_is_current(self):
        committed = json.loads(gen.DATASET.read_text())
        self.assertEqual(committed, gen.dataset(), "rerun: python3 data/generator/gen.py dataset")

    def test_shape(self):
        data = gen.dataset()
        self.assertGreaterEqual(len(data), 30)  # G2
        held = [d for d in data if d["meta"]["split"] == "held_out"]
        self.assertGreaterEqual(len(held), 10)
        self.assertEqual({d["meta"]["kind"] for d in held}, set(gen.KINDS))
        self.assertEqual(len({d["id"] for d in data}), len(data))
        for d in data:
            self.assertEqual(set(d), {"id", "text", "expected", "meta"})
            self.assertEqual(set(d["expected"]), {"sender", "sender_quote", "location", "location_quote",
                                                  "x_km", "y_km", "landmark", "offset_km", "direction",
                                                  "casualties", "casualties_quote", "items"})


class TestInbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "bhl.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_needs_the_loader_first(self):
        with self.assertRaises(SystemExit):
            gen.connect(self.path)

    def test_live_writes_pending_rows_and_bursts(self):
        load_kb.load(self.path)
        conn = gen.connect(self.path)
        sleeps = []
        sent = gen.live(conn, seed=1, pace=8, jitter=0.5, burst_chance=0.3, burst_size=4, count=20,
                        sleep=sleeps.append, out=lambda *_: None)
        self.assertEqual(sent, 20)
        rows = conn.execute("SELECT text, kind, status, attempts FROM inbox").fetchall()
        self.assertEqual(len(rows), 20)
        self.assertTrue(all(r[2] == "pending" and r[3] == 0 and r[1] in gen.KINDS for r in rows))
        self.assertLess(len(sleeps), 20)  # some ticks sent a burst
        self.assertTrue(all(4 <= s <= 12 for s in sleeps))

    def test_burst_command(self):
        load_kb.load(self.path)
        self.assertEqual(gen.main(["--db", str(self.path), "--seed", "3", "burst", "7"]), 0)
        conn = gen.connect(self.path)
        times = {r[0] for r in conn.execute("SELECT received_at FROM inbox")}
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM inbox").fetchone()[0], 7)
        self.assertEqual(len(times), 1)  # all at once


if __name__ == "__main__":
    unittest.main()

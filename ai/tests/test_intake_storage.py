"""Intake on a real shared file: the KB loaded by data/kb/load_kb.py, the store tables by store.init_db. Fake model."""

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest
import store

from intake import loop, storage

REPO = Path(__file__).resolve().parents[2]
CLEAR = json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())[0]
GOOD = json.dumps(CLEAR["expected"])
BAD = json.dumps({**CLEAR["expected"], "casualties": 5})  # does not match "two wounded": a model error


def load_kb_module():
    spec = importlib.util.spec_from_file_location("load_kb", REPO / "data" / "kb" / "load_kb.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["load_kb"] = module  # its dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "bhl.db"
    load_kb_module().load(path)
    conn = storage.connect(path)
    store.init_db(conn)
    yield conn
    conn.close()


def post(db, text=CLEAR["text"], at="2026-12-05T16:02:11Z") -> int:
    return db.execute("INSERT INTO inbox (text, received_at) VALUES (?, ?)", (text, at)).lastrowid


def chat_with(*replies):
    calls = []

    def chat(messages, schema):
        calls.append(1)
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    return chat, calls


def inbox(db, inbox_id):
    return db.execute("SELECT * FROM inbox WHERE id = ?", (inbox_id,)).fetchone()


def test_good_message_becomes_a_request_and_the_row_done(db):
    mid = post(db)
    chat, _ = chat_with(GOOD)
    assert loop.tick(db, chat) == 1
    row = inbox(db, mid)
    assert (row["status"], row["attempts"], row["error"]) == ("done", 0, None) and row["processed_at"]
    req = db.execute("SELECT * FROM requests").fetchone()
    assert (req["id"], req["sender"], req["casualties"], req["received_at"]) == (
        "R-1", "Birch-2", 2, "2026-12-05T16:02:11Z")
    items = dict(db.execute("SELECT sku, requested FROM request_items WHERE request_id = 'R-1'").fetchall())
    assert items == {"tourniquet": 6, "water_l": 4}
    assert db.execute("SELECT inbox_id FROM request_messages WHERE request_id = 'R-1'").fetchone()[0] == mid
    assert db.execute("SELECT type FROM events").fetchone()[0] == "request_created"


def test_ids_go_up_and_split_ids_do_not_count(db):
    chat, _ = chat_with(GOOD)
    post(db)
    loop.tick(db, chat)
    store.save_request(db, {"id": "R-7.1", "status": "open", "received_at": "2026-12-05T16:00:00Z"})
    assert storage.next_request_id(db) == "R-2"


def test_model_that_never_gets_it_right_fails_the_row(db):
    mid = post(db)
    chat, calls = chat_with(BAD)
    assert loop.tick(db, chat) == 1
    row = inbox(db, mid)
    assert row["status"] == "failed" and row["attempts"] == 1 and "casualties" in row["error"] and row["processed_at"]
    assert len(calls) == 3  # first try + 2 retries
    assert db.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0


def test_ollama_down_leaves_the_row_pending_and_stops_the_tick(db):
    first, second = post(db), post(db)
    chat, calls = chat_with(ConnectionError("Failed to connect to Ollama"))
    assert loop.tick(db, chat) == 0
    assert len(calls) == 1  # the second row is not tried
    row = inbox(db, first)
    assert (row["status"], row["attempts"], row["processed_at"]) == ("pending", 1, None)
    assert "ConnectionError" in row["error"]
    assert inbox(db, second)["attempts"] == 0
    chat, _ = chat_with(GOOD)  # Ollama is back: both go through, in order
    assert loop.tick(db, chat) == 2
    # the same message twice from one sender: one request (T7)
    assert [r[0] for r in db.execute("SELECT request_id FROM request_messages ORDER BY inbox_id")] == ["R-1", "R-1"]


def test_crash_inside_the_save_leaves_no_done_row_and_no_request(db, monkeypatch):
    mid = post(db)

    def crash(conn, request, inbox_id=None):
        conn.execute("INSERT INTO requests (id, status, received_at, updated_at) VALUES ('R-1', 'open', 'x', 'x')")
        conn.execute("UPDATE inbox SET status = 'done' WHERE id = ?", (inbox_id,))
        raise RuntimeError("power cut")

    monkeypatch.setattr(store, "save_request", crash)
    chat, _ = chat_with(GOOD)
    assert loop.tick(db, chat) == 0
    assert inbox(db, mid)["status"] == "pending"
    assert db.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0


def test_store_refusal_fails_the_row(db, monkeypatch):
    mid = post(db)

    def refuse(conn, request, inbox_id=None):
        raise store.Refused("bad_quantity", "tourniquet: 0")

    monkeypatch.setattr(store, "save_request", refuse)
    chat, _ = chat_with(GOOD)
    assert loop.tick(db, chat) == 1
    row = inbox(db, mid)
    assert row["status"] == "failed" and "bad_quantity" in row["error"]


def test_busy_file_leaves_the_row_pending(db, tmp_path):
    mid = post(db)
    db.execute("PRAGMA busy_timeout = 50")  # do not wait 5 s in the test
    other = sqlite3.connect(tmp_path / "bhl.db", isolation_level=None)
    other.execute("BEGIN IMMEDIATE")  # another process holds the write lock
    try:
        chat, _ = chat_with(GOOD)
        assert loop.tick(db, chat) == 0
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert inbox(db, mid)["status"] == "pending"
    assert db.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0


def test_aliases_come_from_the_knowledge_base(db):
    aliases = storage.load_aliases(db)
    assert aliases["tq"] == "tourniquet" and aliases["litres of water"] == "water_l"


def test_unknown_error_fails_the_row_after_max_tries_and_the_queue_moves_on(db):
    bad, good = post(db, "poison"), post(db)

    def chat(messages, schema):
        if "poison" in messages[-1]["content"]:
            raise ValueError("HTTP 500")
        return GOOD

    strikes = {}
    assert loop.tick(db, chat, max_tries=2, strikes=strikes) == 0
    assert inbox(db, bad)["status"] == "pending"
    assert loop.tick(db, chat, max_tries=2, strikes=strikes) == 2
    row = inbox(db, bad)
    assert (row["status"], row["attempts"]) == ("failed", 2) and "HTTP 500" in row["error"]
    assert inbox(db, good)["status"] == "done"


def test_ollama_down_never_counts_toward_max_tries(db):
    mid = post(db)
    chat, _ = chat_with(ConnectionError("down"))
    strikes = {}
    for _ in range(4):
        loop.tick(db, chat, max_tries=2, strikes=strikes)
    assert (inbox(db, mid)["status"], inbox(db, mid)["attempts"]) == ("pending", 4)


LANDMARKS = {"landmarks": [{"name": "tree_line", "x_km": 4.2, "y_km": 6.1, "aliases": ["the tree line", "treeline"]},
                           {"name": "water_tower", "x_km": -2.0, "y_km": 3.5, "aliases": ["tower"]}]}  # fmt: skip
NO_PLACE = json.dumps({**CLEAR["expected"], "location": None, "location_quote": None, "landmark": None})


def placed(db, rid, sender="Birch-2", at="2026-12-05T16:00:00Z", source="landmark", xy=(4.2, 6.1)):
    store.save_request(db, {"id": rid, "status": "open", "sender": sender, "x_km": xy[0], "y_km": xy[1],
                            "location_source": source, "received_at": at})  # fmt: skip


def test_landmarks_come_from_the_store_with_their_names(db):
    store.seed(db, LANDMARKS)
    assert storage.load_landmarks(db) == {"tree line": (4.2, 6.1), "the tree line": (4.2, 6.1),
                                          "treeline": (4.2, 6.1), "water tower": (-2.0, 3.5), "tower": (-2.0, 3.5)}


def test_post_comes_from_the_knowledge_base(db):
    assert storage.post_place(db) == (0.0, 0.0)


def test_landmark_message_gets_its_place(db):
    store.seed(db, LANDMARKS)
    post(db)
    loop.tick(db, chat_with(GOOD)[0])
    req = db.execute("SELECT * FROM requests").fetchone()
    assert (req["status"], req["x_km"], req["y_km"], req["location_source"]) == ("open", 4.2, 6.1, "landmark")
    assert req["location_note"] == "near the tree line"


def test_last_place_window_sender_and_source(db):
    placed(db, "R-1", at="2026-12-05T15:50:00Z", xy=(1.0, 1.0))
    placed(db, "R-2", sender="Oak-7", at="2026-12-05T16:01:00Z", xy=(9.0, 9.0))
    placed(db, "R-3", at="2026-12-05T16:01:00Z", source="last_place", xy=(5.0, 5.0))
    assert storage.last_place(db, "birch 2", "2026-12-05T16:00:00Z", 10) == (1.0, 1.0)
    assert storage.last_place(db, "Birch-2", "2026-12-05T16:00:01Z", 10) is None  # 10 min 1 s ago: too old
    assert storage.last_place(db, None, "2026-12-05T16:00:00Z", 10) is None


def test_message_without_a_place_takes_the_recent_one_else_asks(db):
    placed(db, "R-1", at="2026-12-05T15:55:00Z")
    post(db)  # received 16:02:11, 7 min later; a merge window of 5 min keeps it a new request
    loop.tick(db, chat_with(NO_PLACE)[0], merge_window_min=5)
    req = db.execute("SELECT * FROM requests WHERE id = 'R-2'").fetchone()
    assert (req["status"], req["x_km"], req["location_source"]) == ("open", 4.2, "last_place")
    post(db, at="2026-12-05T16:30:00Z")  # past every window
    loop.tick(db, chat_with(NO_PLACE)[0], last_place_min=5)
    req = db.execute("SELECT * FROM requests WHERE id = 'R-3'").fetchone()
    assert (req["status"], req["x_km"]) == ("needs_clarification", None)
    assert req["clarification"].startswith("Where are you?")

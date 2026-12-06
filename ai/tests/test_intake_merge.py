"""T7 / I3: a repeat from the same sender updates their request; no second request, demand never inflated."""

import json

import store
from storekit import proposal

from intake import loop, merge, storage
from intake.location import WHERE


def item(sku, qty, quote="q"):
    return {"sku": sku, "requested": qty, "quote": quote}


def req(items=(), unclear=(), place=(4.2, 6.1), clarification=None, casualties=0):
    x, y = place or (None, None)
    return {"items": list(items), "unclear_items": list(unclear), "x_km": x, "y_km": y,
            "location_source": "landmark" if place else None, "location_note": "tree line" if place else None,
            "clarification": clarification, "casualties": casualties, "casualties_quote": None}


# --- merge rules, no store ---

def test_set_replaces_add_sums_new_sku_is_added():
    old = req([item("tourniquet", 6), item("water_l", 4)])
    new = req([item("tourniquet", 2, "2 more tourniquets"), item("water_l", 3), item("bandage", 5)], place=None)
    out = merge.merge(old, new, {"tourniquet": "add", "water_l": "set", "bandage": "set"}, place_stated=False)
    assert {i["sku"]: i["requested"] for i in out["items"]} == {"tourniquet": 8, "water_l": 3, "bandage": 5}
    assert out["items"][0]["quote"] == "q + 2 more tourniquets"
    assert (out["status"], out["x_km"], out["location_source"]) == ("open", 4.2, "landmark")


def test_add_for_a_new_sku_is_its_quantity():
    out = merge.merge(req(), req([item("water_l", 2)]), {"water_l": "add"}, place_stated=True)
    assert out["items"] == [item("water_l", 2)]


def test_answer_with_a_quantity_clears_the_unclear_item():
    old = req(unclear=[{"sku": "water_l", "quote": "some water", "question": "How many water?"}],
              clarification="How many water?")
    out = merge.merge(old, req([item("water_l", 4)], place=None), {"water_l": "set"}, place_stated=False)
    assert (out["items"], out["unclear_items"], out["status"], out["clarification"]) == (
        [item("water_l", 4)], [], "open", None)


def test_vague_mention_keeps_the_quantity_and_more_asks():
    old = req([item("water_l", 4)])
    vague = req(unclear=[{"sku": "water_l", "quote": "water", "question": "How many water?"}], place=None)
    out = merge.merge(old, vague, {"water_l": "set"}, place_stated=False)
    assert (out["items"], out["unclear_items"], out["status"]) == ([item("water_l", 4)], [], "open")
    out = merge.merge(old, vague, {"water_l": "add"}, place_stated=False)
    assert (out["items"], out["status"], out["clarification"]) == (
        [item("water_l", 4)], "needs_clarification", "How many more water?")


def test_place_kept_when_not_stated_replaced_when_stated_asked_when_unknown():
    old = req([item("water_l", 4)])
    elsewhere = {**req(place=(1.0, 2.0)), "location_source": "message"}
    assert merge.merge(old, elsewhere, {}, place_stated=True)["x_km"] == 1.0
    unknown = req(place=None, clarification="Where is 'the barn'? Send grid x y in km.")
    out = merge.merge(old, unknown, {}, place_stated=True)
    assert (out["x_km"], out["status"], out["clarification"]) == (
        None, "needs_clarification", "Where is 'the barn'? Send grid x y in km.")


def test_where_are_you_is_answered_by_a_place_and_kept_without_one():
    old = req([item("water_l", 4)], place=None, clarification=WHERE)
    assert merge.merge(old, req(place=None, clarification=WHERE), {}, place_stated=False)["clarification"] == WHERE
    out = merge.merge(old, req(place=(1.0, 2.0)), {}, place_stated=True)
    assert (out["status"], out["clarification"], out["x_km"]) == ("open", None, 1.0)


def test_sticky_questions_stay():
    old = req(clarification="What is 'bandaj'? Did you mean bandage? Possible repeat of R-1 (3 min ago). Confirm?")
    out = merge.merge(old, req(place=None, clarification="What is 'flux'?"), {}, place_stated=False)
    assert out["clarification"] == (
        "What is 'bandaj'? Did you mean bandage? Possible repeat of R-1 (3 min ago). Confirm? What is 'flux'?")
    assert out["status"] == "needs_clarification"


def test_casualties_take_the_latest_report():
    old = req(casualties=2)
    assert merge.merge(old, req(place=None, casualties=None), {}, False)["casualties"] == 2
    assert merge.merge(old, {**req(place=None, casualties=3), "casualties_quote": "three wounded"}, {}, False)[
        "casualties"] == 3


def test_how_many_wounded_stays_until_a_message_gives_the_number():
    old = req(clarification="How many wounded?")  # the store keeps an unknown number of wounded as 0
    assert merge.merge(old, req(place=None, casualties=None), {}, False)["status"] == "needs_clarification"
    answered = merge.merge(old, req(place=None, casualties=3), {}, False)
    assert (answered["status"], answered["clarification"], answered["casualties"]) == ("open", None, 3)


# --- through the loop, real store ---

BASE = {"sender": "Birch-2", "sender_quote": "this is Birch-2", "location": None, "location_quote": None,
        "x_km": None, "y_km": None, "landmark": None, "offset_km": None, "direction": None,
        "casualties": None, "casualties_quote": None}


def message(db, text, at, sender="Birch-2", items=(), grid=None):
    """Post `text` to the inbox and return a fake model reply for it."""
    db.execute("INSERT INTO inbox (text, received_at) VALUES (?, ?)", (text, at))
    reply = {**BASE, "sender": sender, "sender_quote": f"this is {sender}", "items": [
        {"name": n, "quantity": q, "mode": m, "quote": quote, "mode_quote": mq} for n, q, m, quote, mq in items]}
    if grid:
        reply.update(location=f"grid {grid[0]} {grid[1]}", location_quote=f"grid {grid[0]} {grid[1]}",
                     x_km=grid[0], y_km=grid[1])
    return json.dumps(reply)


def run(db, *replies):
    queue = list(replies)
    loop.tick(db, lambda messages, schema: queue.pop(0))


def requests(db):
    return {r["id"]: {i["sku"]: i["requested"] for i in storage.load_request(db, r["id"])["items"]}
            for r in db.execute("SELECT id FROM requests ORDER BY id")}


SIX = ("tourniquets", 6, "set", "six tourniquets", None)
FIRST = "this is Birch-2, need six tourniquets, grid 4 6"


def test_repeat_never_inflates_demand(db):
    a = message(db, FIRST, "2026-12-05T16:00:00Z", items=[SIX], grid=(4, 6))
    b = message(db, "this is Birch-2, need six tourniquets", "2026-12-05T16:03:00Z", items=[SIX])
    run(db, a, b)
    assert requests(db) == {"R-1": {"tourniquet": 6}}
    assert db.execute("SELECT COUNT(*) FROM request_messages WHERE request_id = 'R-1'").fetchone()[0] == 2
    assert db.execute("SELECT x_km FROM requests").fetchone()[0] == 4  # no place in the repeat: kept
    assert [r[0] for r in db.execute("SELECT type FROM events WHERE request_id = 'R-1'")] == [
        "request_created", "request_updated"]


def test_correction_then_more(db):
    run(db, message(db, FIRST, "2026-12-05T16:00:00Z", items=[SIX], grid=(4, 6)))
    run(db, message(db, "this is Birch-2, make it 4 tourniquets", "2026-12-05T16:04:00Z",
                    items=[("tourniquets", 4, "set", "4 tourniquets", None)]))
    run(db, message(db, "this is Birch-2, 2 more tourniquets", "2026-12-05T16:12:00Z",
                    items=[("tourniquets", 2, "add", "2 more tourniquets", "more")]))  # 8 min after the last one
    assert requests(db) == {"R-1": {"tourniquet": 6}}


def test_late_message_and_other_sender_make_new_requests(db):
    run(db, message(db, FIRST, "2026-12-05T16:00:00Z", items=[SIX], grid=(4, 6)))
    run(db, message(db, "this is Oak-7, need six tourniquets, grid 4 6", "2026-12-05T16:01:00Z", sender="Oak-7",
                    items=[SIX], grid=(4, 6)))
    run(db, message(db, FIRST, "2026-12-05T16:10:01Z", items=[SIX], grid=(4, 6)))  # 10 min 1 s later
    assert list(requests(db)) == ["R-1", "R-2", "R-3"]


def test_answer_to_our_question_merges_at_any_age(db):
    run(db, message(db, "this is Birch-2, need six tourniquets", "2026-12-05T16:00:00Z", items=[SIX]))
    assert db.execute("SELECT status FROM requests").fetchone()[0] == "needs_clarification"  # Where are you?
    run(db, message(db, "this is Birch-2, grid 4 6", "2026-12-05T17:00:00Z", grid=(4, 6)))
    row = db.execute("SELECT * FROM requests").fetchone()
    assert (row["id"], row["status"], row["x_km"], row["clarification"]) == ("R-1", "open", 4, None)
    assert requests(db) == {"R-1": {"tourniquet": 6}}


def test_repeat_after_a_flight_is_a_new_request_to_confirm(db):
    run(db, message(db, FIRST, "2026-12-05T16:00:00Z", items=[SIX], grid=(4, 6)))
    p = proposal("R-1", tourniquet=6)
    store.approve_flight(db, p["request_id"], p["drone_id"], p["spool_type_id"], p["items"])
    run(db, message(db, FIRST, "2026-12-05T16:05:00Z", items=[SIX], grid=(4, 6)))
    row = db.execute("SELECT * FROM requests WHERE id = 'R-2'").fetchone()
    assert row["status"] == "needs_clarification"
    assert row["clarification"] == "Possible repeat of R-1 (5 min ago). Confirm?"
    assert requests(db)["R-1"] == {"tourniquet": 6}


WATER = ("water", None, "set", "some water", None)


def split(db):
    """16:00 Birch-2 asks for tourniquets and some water; the operator sends the tourniquets, the water waits in R-1.1."""
    run(db, message(db, "this is Birch-2, need six tourniquets and some water, grid 4 6", "2026-12-05T16:00:00Z",
                    items=[SIX, WATER], grid=(4, 6)))
    store.split_and_approve(db, "R-1", "D-1", "spool-10km", {"tourniquet": 6})


def test_repeat_after_a_split_does_not_order_the_flown_items_again(db):
    split(db)
    run(db, message(db, "this is Birch-2, need six tourniquets and some water", "2026-12-05T16:04:00Z",
                    items=[SIX, WATER]))
    assert requests(db) == {"R-1": {"tourniquet": 6}, "R-1.1": {}}
    assert [u["sku"] for u in storage.load_request(db, "R-1.1")["unclear_items"]] == ["water_l"]


def test_more_after_a_split_is_added(db):
    split(db)
    run(db, message(db, "this is Birch-2, 2 more tourniquets", "2026-12-05T16:04:00Z",
                    items=[("tourniquets", 2, "add", "2 more tourniquets", "more")]))
    assert requests(db)["R-1.1"] == {"tourniquet": 2}


def test_request_waiting_for_the_operator_does_not_trap_later_messages(db):
    run(db, message(db, "this is Birch-2, need six tourniquets and 2 bandaj, grid 4 6", "2026-12-05T16:00:00Z",
                    items=[SIX, ("bandaj", 2, "set", "2 bandaj", None)], grid=(4, 6)))
    assert "What is 'bandaj'?" in db.execute("SELECT clarification FROM requests").fetchone()[0]
    run(db, message(db, FIRST, "2026-12-05T19:00:00Z", items=[SIX], grid=(4, 6)))
    assert list(requests(db)) == ["R-1", "R-2"]
    assert db.execute("SELECT status FROM requests WHERE id = 'R-2'").fetchone()[0] == "open"


def test_held_request_still_merges_and_stays_held(db):
    run(db, message(db, FIRST, "2026-12-05T16:00:00Z", items=[SIX], grid=(4, 6)))
    store.hold_request(db, "R-1", "operator")
    run(db, message(db, "this is Birch-2, make it 4 tourniquets", "2026-12-05T16:03:00Z",
                    items=[("tourniquets", 4, "set", "4 tourniquets", None)]))
    assert requests(db) == {"R-1": {"tourniquet": 4}}
    assert db.execute("SELECT held_at FROM requests").fetchone()[0] is not None

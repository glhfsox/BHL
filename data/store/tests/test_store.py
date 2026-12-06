import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from store import (Refused, append_event, approve_flight, cancel_request, closed_by, connect, decide, edit_request, events_after,
                   hold_request, init_db, mark_overdue, merge_request, open_proposals, release_request, report_flight, save_request, seed,
                   set_drone_status, split_and_approve, start_flight, verify_chain)
from store.manual import recover_failed_inbox

HERE = Path(__file__).parent
SEED = json.loads((HERE.parent / "seed" / "demo.json").read_text())

R12 = {"id": "R-12", "status": "open", "sender": "Birch-2", "x_km": 4.2, "y_km": 6.1,
       "location_source": "landmark", "location_note": "near the tree line", "casualties": 2,
       "items": [{"sku": "tourniquet", "requested": 6, "quote": "need six tourniquets"},
                 {"sku": "water_l", "requested": 4, "quote": "four litres of water"}]}

# #40: six tourniquets and "some water" (no quantity yet).
R20 = {"id": "R-20", "status": "needs_clarification", "sender": "Birch-2", "x_km": 4.2, "y_km": 6.1,
       "location_source": "landmark", "casualties": 2, "clarification": "How much water?",
       "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}],
       "unclear_items": [{"sku": "water_l", "quote": "and some water", "question": "How much water?"}]}


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = connect(Path(self.dir.name) / "bhl.db")
        self.db.executescript((HERE / "kb_stub.sql").read_text())
        init_db(self.db)
        init_db(self.db)  # idempotent
        seed(self.db, SEED)
        self.db.execute("INSERT INTO inbox (id, text, received_at) VALUES (14, 'Base, this is Birch-2...', '2026-12-05T16:02:11Z')")
        save_request(self.db, R12, inbox_id=14)

    def tearDown(self):
        self.db.close()
        self.dir.cleanup()

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def state(self, rid="R-12"):
        return self.one("SELECT * FROM v_request_state WHERE request_id = ?", rid)


class StoreTest(StoreCase):

    def stock(self, sku):
        return self.one("SELECT on_hand FROM v_stock WHERE sku = ?", sku)["on_hand"]

    def failed_inbox(self):
        self.db.execute(
            """INSERT INTO inbox (id, text, received_at, status, attempts, error)
               VALUES (15, 'Birch-2 again', '2026-12-05T16:04:00Z', 'failed', 3, 'bad extraction')"""
        )

    def test_operator_recovery_consumes_message_once_across_connections(self):
        self.failed_inbox()
        payload = {"inboxId": 15, "mode": "new", "sender": "Birch-2", "xKm": 4.2, "yKm": 6.1,
                   "items": [{"sku": "water_l", "quantity": 4}]}

        def submit():
            conn = connect(Path(self.dir.name) / "bhl.db")
            try:
                return recover_failed_inbox(conn, payload)
            except Refused as exc:
                return exc.reason
            finally:
                conn.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(submit), pool.submit(submit)]
            self.assertCountEqual([future.result() for future in results], ["R-13", "inbox_not_failed"])
        self.assertEqual(self.state("R-13")["received_at"], "2026-12-05T16:04:00Z")
        self.assertEqual(tuple(self.one("SELECT status, error, attempts FROM inbox WHERE id = 15")),
                         ("done", "bad extraction", 3))
        self.assertEqual(self.one("SELECT request_id FROM request_messages WHERE inbox_id = 15")[0], "R-13")
        self.assertEqual(self.one("SELECT quote FROM request_items WHERE request_id = 'R-13'")[0],
                         "entered by operator")
        events = self.db.execute("SELECT payload FROM events WHERE request_id = 'R-13'").fetchall()
        self.assertEqual([json.loads(event[0])["source"] for event in events], ["operator"])
        self.assertIsNone(verify_chain(self.db))

    def test_operator_repeat_requires_explicit_target_and_preserves_unmentioned_items(self):
        self.failed_inbox()
        original_received_at = self.state()["received_at"]
        payload = {"inboxId": 15, "mode": "repeat", "items": [{"sku": "water_l", "quantity": 7}]}
        with self.assertRaisesRegex(Refused, "bad_target"):
            recover_failed_inbox(self.db, payload)
        with self.assertRaises(sqlite3.IntegrityError):
            recover_failed_inbox(self.db, {**payload, "requestId": "R-12",
                                            "items": [{"sku": "unknown", "quantity": 1}]})
        self.assertEqual(self.one("SELECT status FROM inbox WHERE id = 15")[0], "failed")
        self.assertEqual(recover_failed_inbox(self.db, {**payload, "requestId": "R-12"}), "R-12")
        rows = self.db.execute("SELECT sku, requested FROM request_items WHERE request_id = 'R-12'").fetchall()
        self.assertCountEqual([tuple(r) for r in rows], [("tourniquet", 6), ("water_l", 7)])
        self.assertEqual(self.state()["received_at"], original_received_at)

    # requests

    def test_save_request_marks_inbox_done_and_links_it(self):
        self.assertEqual(self.one("SELECT status FROM inbox WHERE id = 14")["status"], "done")
        self.assertEqual(self.one("SELECT inbox_id FROM request_messages WHERE request_id = 'R-12'")["inbox_id"], 14)
        self.assertEqual(self.state()["state"], "open")
        self.assertEqual(self.state()["confirmed_need"], 10)

    def test_repeat_updates_request(self):
        self.db.execute("INSERT INTO inbox (id, text, received_at) VALUES (15, 'Birch-2 again', '2026-12-05T16:04:00Z')")
        kind = save_request(self.db, {**R12, "items": [{"sku": "tourniquet", "requested": 8, "quote": "eight"}]}, inbox_id=15)
        self.assertEqual(kind, "updated")
        self.assertEqual(self.one("SELECT COUNT(*) n FROM requests")["n"], 1)
        self.assertEqual(self.one("SELECT COUNT(*) n FROM request_messages")["n"], 2)
        self.assertEqual(self.state()["confirmed_need"], 8)

    def test_save_request_rolls_back_on_bad_sku(self):
        self.db.execute("INSERT INTO inbox (id, text, received_at) VALUES (16, 'x', '2026-12-05T16:05:00Z')")
        bad = {**R12, "id": "R-13", "items": [{"sku": "no_such", "requested": 1, "quote": "q"}]}
        with self.assertRaises(sqlite3.IntegrityError):
            save_request(self.db, bad, inbox_id=16)
        self.assertIsNone(self.one("SELECT 1 FROM requests WHERE id = 'R-13'"))
        self.assertEqual(self.one("SELECT status FROM inbox WHERE id = 16")["status"], "pending")

    def test_needs_clarification_is_never_approved(self):
        save_request(self.db, {**R12, "id": "R-14", "status": "needs_clarification", "x_km": None, "y_km": None,
                               "clarification": "Where are you?"})
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-14", "D-1", "spool-10km", {"tourniquet": 1})
        self.assertEqual(e.exception.reason, "request_not_open")

    def test_hold_and_release(self):
        hold_request(self.db, "R-12", "place unreachable")
        self.assertTrue(self.state()["held"])
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        self.assertEqual(e.exception.reason, "request_held")
        with self.assertRaises(Refused):
            hold_request(self.db, "R-12")
        release_request(self.db, "R-12")
        self.assertFalse(self.state()["held"])
        with self.assertRaises(Refused) as e:
            release_request(self.db, "R-99")
        self.assertEqual(e.exception.reason, "unknown_request")

    # flights

    def test_full_delivery_closes_request(self):
        fid = approve_flight(self.db, "R-12", "D-3", "spool-10km", {"tourniquet": 6, "water_l": 2},
                             payload={"round_id": "r1", "attempt": 1})
        self.assertEqual(fid, "F-1")
        f = self.one("SELECT * FROM flights WHERE flight_id = 'F-1'")
        self.assertAlmostEqual(f["distance_km"], 7.406, places=3)
        self.assertAlmostEqual(f["cargo_kg"], 2.48, places=3)
        self.assertEqual(self.state()["state"], "in_progress")
        self.assertEqual(self.stock("tourniquet"), 34)
        self.assertEqual(self.one("SELECT on_hand FROM v_spools WHERE spool_type_id = 'spool-10km'")["on_hand"], 9)
        self.assertEqual(self.one("SELECT status FROM fleet WHERE drone_id = 'D-3'")["status"], "in_flight")

        start_flight(self.db, fid, 7.4)
        report_flight(self.db, {"flight_id": fid, "outcome": "delivered", "at_km": 7.4, "source": "simulator"})
        self.assertEqual(self.one("SELECT status FROM fleet WHERE drone_id = 'D-3'")["status"], "ready")
        self.assertEqual(self.state()["state"], "open")  # 2 L of water still needed
        self.assertEqual(self.state()["confirmed_need"], 2)

        approve_flight(self.db, "R-12", "D-3", "spool-10km", {"water_l": 2})
        report_flight(self.db, {"flight_id": "F-2", "outcome": "delivered"})
        self.assertEqual(self.state()["state"], "closed")
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-12", "D-1", "spool-10km", {"water_l": 1})
        self.assertEqual(e.exception.reason, "request_not_open")

    def test_lost_writes_off_and_reopens(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 4})
        start_flight(self.db, fid, 7.4)
        report_flight(self.db, {"flight_id": fid, "outcome": "lost", "cause": "fiber_break", "at_km": 6.1})
        self.assertEqual(self.one("SELECT status FROM fleet WHERE drone_id = 'D-1'")["status"], "lost")
        self.assertEqual(self.stock("tourniquet"), 36)
        self.assertEqual(self.one("SELECT lost FROM v_stock WHERE sku = 'tourniquet'")["lost"], 4)
        self.assertEqual(self.state()["state"], "open")
        self.assertEqual(self.state()["planned_need"], 10)

    def test_returned_puts_cargo_back(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 4})
        report_flight(self.db, {"flight_id": fid, "outcome": "returned", "cause": "wind"})
        self.assertEqual(self.stock("tourniquet"), 40)
        self.assertEqual(self.one("SELECT on_hand FROM v_spools WHERE spool_type_id = 'spool-10km'")["on_hand"], 9)

    def test_partial_drop_returns_rest(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 6})
        report_flight(self.db, {"flight_id": fid, "outcome": "delivered", "dropped": [{"sku": "tourniquet", "qty": 4}]})
        self.assertEqual(self.stock("tourniquet"), 36)
        self.assertEqual(self.one("SELECT delivered FROM v_item_needs WHERE sku = 'tourniquet'")["delivered"], 4)

    def test_report_only_once(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        report_flight(self.db, {"flight_id": fid, "outcome": "delivered"})
        with self.assertRaises(Refused) as e:
            report_flight(self.db, {"flight_id": fid, "outcome": "lost"})
        self.assertEqual(e.exception.reason, "already_reported")

    def test_overdue_then_operator_report(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        start_flight(self.db, fid, 5)
        mark_overdue(self.db, fid)
        self.assertEqual(self.state()["state"], "in_progress")
        report_flight(self.db, {"flight_id": fid, "outcome": "lost", "cause": "unknown", "source": "operator"})
        self.assertEqual(self.one("SELECT report_source FROM flights WHERE flight_id = ?", fid)["report_source"], "operator")

    def test_refusals(self):
        cases = [
            (("R-99", "D-1", "spool-10km", {"tourniquet": 1}), "unknown_request"),
            (("R-12", "D-1", "spool-10km", {"tourniquet": 7}), "over_need"),
            (("R-12", "D-1", "spool-10km", {"bandage": 1}), "over_need"),
            (("R-12", "D-9", "spool-10km", {"tourniquet": 1}), "unknown_drone"),
            (("R-12", "D-1", "spool-99km", {"tourniquet": 1}), "no_spool"),
            (("R-12", "D-1", "spool-10km", {}), "empty_cargo"),
        ]
        for args, reason in cases:
            with self.subTest(reason=reason), self.assertRaises(Refused) as e:
                approve_flight(self.db, *args)
            self.assertEqual(e.exception.reason, reason)
        approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        self.assertEqual(e.exception.reason, "drone_not_ready")
        self.assertEqual(self.one("SELECT COUNT(*) n FROM flights")["n"], 1)

    def test_no_stock(self):
        self.db.execute("UPDATE stock SET initial_qty = 2 WHERE sku = 'tourniquet'")
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 3})
        self.assertEqual(e.exception.reason, "no_stock")

    def test_drone_maintenance(self):
        set_drone_status(self.db, "D-2", "maintenance", "prop damaged")
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-12", "D-2", "spool-10km", {"tourniquet": 1})
        self.assertEqual(e.exception.reason, "drone_not_ready")
        set_drone_status(self.db, "D-2", "ready")
        with self.assertRaises(Refused):
            set_drone_status(self.db, "D-2", "lost")
        types = [e["type"] for e in events_after(self.db, 0, ["drone_unavailable", "drone_ready"])]
        self.assertEqual(types, ["drone_unavailable", "drone_ready"])

    # events

    def test_rejection_event_without_flight(self):
        append_event(self.db, "proposal_rejected", request_id="R-12",
                     payload={"reason_tag": "skip", "reason_text": "", "attempt": 1})
        e = events_after(self.db, 0, ["proposal_rejected"])[0]
        self.assertIsNone(e["flight_id"])
        self.assertEqual(json.loads(e["payload"])["reason_tag"], "skip")

    def test_chain_holds_and_detects_tampering(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        report_flight(self.db, {"flight_id": fid, "outcome": "delivered"})
        self.assertIsNone(verify_chain(self.db))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE events SET payload = '{}' WHERE id = 2")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM events")
        # bypass the trigger to simulate tampering with the file
        self.db.execute("DROP TRIGGER events_no_update")
        self.db.execute("UPDATE events SET payload = '{\"x\":1}' WHERE id = 2")
        self.assertEqual(verify_chain(self.db), 2)

    def test_two_connections_share_one_chain(self):
        other = connect(Path(self.dir.name) / "bhl.db")
        try:
            for i in range(5):
                append_event(self.db, "a", payload={"i": i})
                append_event(other, "b", payload={"i": i})
            self.assertIsNone(verify_chain(self.db))
        finally:
            other.close()

    # review fixes

    def test_partial_update_keeps_other_fields(self):
        save_request(self.db, {"id": "R-12", "casualties": 3})
        r = self.one("SELECT * FROM requests WHERE id = 'R-12'")
        self.assertEqual((r["sender"], r["x_km"], r["casualties"]), ("Birch-2", 4.2, 3))
        self.assertEqual(self.one("SELECT COUNT(*) n FROM request_items WHERE request_id = 'R-12'")["n"], 2)
        payload = json.loads(events_after(self.db, 0, ["request_updated"])[-1]["payload"])
        self.assertEqual(payload["request"]["location_note"], "near the tree line")
        self.assertEqual(len(payload["request"]["items"]), 2)

    def test_empty_dropped_list_means_nothing_dropped(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 3})
        report_flight(self.db, {"flight_id": fid, "outcome": "delivered", "dropped": []})
        self.assertEqual(self.one("SELECT dropped FROM flight_cargo WHERE flight_id = ?", fid)["dropped"], 0)
        self.assertEqual(self.stock("tourniquet"), 40)

    def test_bad_input_is_refused_not_integrity_error(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 3})
        for report in ({"dropped": [{"sku": "tourniquet", "qty": -1}]}, {"source": "sim"},
                       {"dropped": [{"sku": "tourniquet", "qty": 1.5}]}):
            with self.subTest(report=report), self.assertRaises(Refused) as e:
                report_flight(self.db, {"flight_id": fid, "outcome": "delivered", **report})
            self.assertEqual(e.exception.reason, "bad_report")
        for qty in (1.5, 0, True):
            with self.subTest(qty=qty), self.assertRaises(Refused) as e:
                approve_flight(self.db, "R-12", "D-2", "spool-10km", {"tourniquet": qty})
            self.assertEqual(e.exception.reason, "bad_quantity")
        with self.assertRaises(Refused):
            save_request(self.db, {"id": "R-12", "items": [{"sku": "bandage", "requested": 2.5, "quote": "q"}]})

    def test_failed_commit_leaves_no_open_transaction(self):
        from store import tx
        self.db.execute("PRAGMA defer_foreign_keys = ON")
        with self.assertRaises(sqlite3.IntegrityError):
            with tx(self.db):
                self.db.execute("PRAGMA defer_foreign_keys = ON")
                self.db.execute("INSERT INTO flight_cargo (flight_id, sku, loaded) VALUES ('F-404', 'tourniquet', 1)")
        self.assertFalse(self.db.in_transaction)
        hold_request(self.db, "R-12")
        self.assertTrue(self.state()["held"])

    def test_not_closed_while_a_flight_is_in_the_air(self):
        approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 3})
        approve_flight(self.db, "R-12", "D-2", "spool-10km", {"tourniquet": 3})
        report_flight(self.db, {"flight_id": "F-1", "outcome": "delivered"})
        save_request(self.db, {"id": "R-12", "items": [{"sku": "tourniquet", "requested": 3, "quote": "three"}]})
        self.assertEqual(self.state()["state"], "in_progress")
        report_flight(self.db, {"flight_id": "F-2", "outcome": "delivered"})
        self.assertEqual(self.state()["state"], "closed")
        with self.assertRaises(Refused) as e:
            hold_request(self.db, "R-12")
        self.assertEqual(e.exception.reason, "request_closed")

    def test_drone_status_tags(self):
        fid = approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 1})
        report_flight(self.db, {"flight_id": fid, "outcome": "lost", "cause": "shot_down"})
        with self.assertRaises(Refused) as e:
            set_drone_status(self.db, "D-1", "ready")
        self.assertEqual(e.exception.reason, "drone_lost")
        with self.assertRaises(Refused) as e:
            set_drone_status(self.db, "D-2", "ready")
        self.assertEqual(e.exception.reason, "no_change")

    def test_landmark_lookup(self):
        row = self.one("SELECT l.x_km, l.y_km FROM landmark_aliases a JOIN landmarks l USING (name) WHERE a.alias = ?",
                       "the tree line")
        self.assertEqual((row["x_km"], row["y_km"]), (4.2, 6.1))



class SplitTest(StoreCase):
    def setUp(self):
        super().setUp()
        self.db.execute("INSERT INTO inbox (id, text, received_at) VALUES (20, 'six tourniquets and some water', '2026-12-05T16:30:00Z')")
        save_request(self.db, {**R20, "received_at": "2026-12-05T16:30:00Z"}, inbox_id=20)

    def refused(self, reason, *args, rid="R-20"):
        events = self.one("SELECT COUNT(*) FROM events")[0]
        with self.assertRaises(Refused) as e:
            split_and_approve(self.db, rid, *(args or ("D-1", "spool-10km", {"tourniquet": 2})))
        self.assertEqual(e.exception.reason, reason)
        self.assertEqual(self.one("SELECT COUNT(*) FROM events")[0], events)

    def test_unclear_items_saved_and_replaced(self):
        rows = self.db.execute("SELECT sku, question FROM request_unclear_items WHERE request_id = 'R-20'").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("water_l", "How much water?")])
        save_request(self.db, {"id": "R-20", "unclear_items": []})
        self.assertIsNone(self.one("SELECT 1 FROM request_unclear_items WHERE request_id = 'R-20'"))
        self.assertEqual(self.state("R-20")["planned_need"], 6)  # unclear items never count
        with self.assertRaises(Refused) as e:
            save_request(self.db, {"id": "R-21", "status": "open", "items": R20["items"],
                                   "unclear_items": [{"sku": "tourniquet", "quote": "q", "question": "?"}]})
        self.assertEqual(e.exception.reason, "item_twice")

    def test_split_and_approve(self):
        out = split_and_approve(self.db, "R-20", "D-1", "spool-10km", {"tourniquet": 6}, {"round_id": 3})
        self.assertEqual(out["new_request_id"], "R-20.1")
        self.assertEqual(self.state("R-20")["state"], "in_progress")
        self.assertIsNone(self.one("SELECT clarification FROM requests WHERE id = 'R-20'")[0])
        new = self.one("SELECT * FROM requests WHERE id = 'R-20.1'")
        self.assertEqual((new["status"], new["split_from"], new["sender"], new["x_km"], new["casualties"],
                          new["clarification"], new["received_at"]),
                         ("needs_clarification", "R-20", "Birch-2", 4.2, 2, "How much water?", "2026-12-05T16:30:00Z"))
        self.assertEqual(self.one("SELECT sku FROM request_unclear_items WHERE request_id = 'R-20.1'")[0], "water_l")
        self.assertIsNone(self.one("SELECT 1 FROM request_unclear_items WHERE request_id = 'R-20'"))
        self.assertIsNone(self.one("SELECT 1 FROM request_items WHERE request_id = 'R-20.1'"))
        self.assertEqual(self.one("SELECT inbox_id FROM request_messages WHERE request_id = 'R-20.1'")[0], 20)
        evs = self.db.execute("SELECT type, request_id, flight_id, payload FROM events ORDER BY id DESC LIMIT 3").fetchall()[::-1]
        self.assertEqual([(e["type"], e["request_id"]) for e in evs],
                         [("request_created", "R-20.1"), ("request_split", "R-20"), ("proposal_approved", "R-20")])
        self.assertEqual(json.loads(evs[1]["payload"]), {"new_request_id": "R-20.1", "moved_skus": ["water_l"]})
        self.assertEqual(json.loads(evs[0]["payload"])["request"]["split_from"], "R-20")
        self.assertEqual((evs[2]["flight_id"], json.loads(evs[2]["payload"])["round_id"]), (out["flight_id"], 3))
        self.assertIsNone(verify_chain(self.db))

    def test_refusal_in_approve_undoes_split(self):
        set_drone_status(self.db, "D-1", "maintenance")
        self.refused("drone_not_ready")
        self.refused("over_need", "D-2", "spool-10km", {"tourniquet": 7})
        self.assertEqual(self.state("R-20")["state"], "needs_clarification")
        self.assertIsNone(self.one("SELECT 1 FROM requests WHERE id = 'R-20.1'"))
        self.assertEqual(self.one("SELECT request_id FROM request_unclear_items")[0], "R-20")

    def test_split_refusals(self):
        self.refused("unknown_request", rid="R-99")
        self.refused("not_needs_clarification", rid="R-12")
        save_request(self.db, {"id": "R-22", "status": "needs_clarification", "clarification": "Where are you?",
                               "items": R20["items"], "unclear_items": R20["unclear_items"]})
        self.refused("no_location", rid="R-22")
        save_request(self.db, {"id": "R-23", "status": "needs_clarification", "x_km": 1.0, "y_km": 1.0,
                               "unclear_items": R20["unclear_items"]})
        self.refused("no_clear_items", rid="R-23")
        save_request(self.db, {"id": "R-24", "status": "needs_clarification", "x_km": 1.0, "y_km": 1.0,
                               "items": R20["items"]})
        self.refused("nothing_unclear", rid="R-24")
        hold_request(self.db, "R-20")
        self.refused("request_held")

    def test_second_split_and_plain_approve(self):
        split_and_approve(self.db, "R-20", "D-1", "spool-10km", {"tourniquet": 6})
        self.refused("not_needs_clarification")  # the parent is open now
        with self.assertRaises(Refused) as e:
            approve_flight(self.db, "R-20.1", "D-2", "spool-10km", {"water_l": 1})
        self.assertEqual(e.exception.reason, "request_not_open")
        save_request(self.db, {"id": "R-20.1", "items": [{"sku": "water_l", "requested": 2, "quote": "two litres"}],
                               "unclear_items": [{"sku": "bandage", "quote": "bandages", "question": "How many bandages?"}]})
        self.assertEqual(split_and_approve(self.db, "R-20.1", "D-2", "spool-10km", {"water_l": 2})["new_request_id"],
                         "R-20.1.1")


class DecideTest(StoreCase):
    """#71: one path for the operator's decision, from the IDE chat or a UI."""

    def made(self, rid="R-12", round_id="r1", state="open", drone="D-1", items=None):
        proposal = {"request_id": rid, "drone_id": drone, "spool_type_id": "spool-10km", "items": items or {"tourniquet": 4}}
        return append_event(self.db, "proposal_made", request_id=rid, payload={
            "round_id": round_id, "attempt": 1, "proposal": proposal, "score": {"total": 120.0}, "card": "the card text",
            "checks": [{"check": "request", "ok": True, "state": state, "held": False}]})

    def last(self):
        e = self.one("SELECT * FROM events ORDER BY id DESC LIMIT 1")
        return e["type"], json.loads(e["payload"]), e["flight_id"]

    def refused(self, reason, *args, **kwargs):
        with self.assertRaises(Refused) as e:
            decide(self.db, *args, **kwargs)
        self.assertEqual(e.exception.reason, reason)
        return e.exception.detail

    def test_approve_creates_the_flight_with_the_cards_numbers(self):
        pid = self.made()
        self.assertEqual([e["id"] for e in open_proposals(self.db)], [pid])
        out = decide(self.db, pid, "approve", via="ui")
        type, payload, flight_id = self.last()
        self.assertEqual((type, flight_id), ("proposal_approved", out["flight_id"]))
        self.assertEqual((payload["via"], payload["round_id"], payload["attempt"], payload["score"], payload["items"]),
                         ("ui", "r1", 1, {"total": 120.0}, {"tourniquet": 4}))
        self.assertTrue({"card", "proposal"}.isdisjoint(payload))
        self.assertEqual(open_proposals(self.db), [])
        self.assertEqual(closed_by(self.db, pid)["type"], "proposal_approved")
        self.assertIsNone(verify_chain(self.db))

    def test_second_decision_is_refused_whichever_side(self):
        pid = self.made()
        self.assertEqual(decide(self.db, pid, "skip", via="ui"), {})
        events = self.one("SELECT COUNT(*) FROM events")[0]
        self.assertIn("proposal_rejected via ui", self.refused("already_decided", pid, "approve"))
        self.refused("already_decided", pid, "hold")
        ended = self.made(round_id="r2")  # the round ended (cancelled, or the UI card timed out)
        append_event(self.db, "round_ended", payload={"round_id": "r2", "state": "cancelled"})
        self.refused("already_decided", ended, "approve")
        self.assertEqual(self.one("SELECT COUNT(*) FROM events")[0], events + 2)
        self.assertIsNone(self.one("SELECT 1 FROM flights"))
        self.assertFalse(self.state()["held"])

    def test_rejections(self):
        self.assertEqual(decide(self.db, self.made(round_id="a"), "hold"), {})
        self.assertTrue(self.state()["held"])
        out = decide(self.db, self.made(round_id="b"), "hold", via="ui")  # held already: the rejection stands
        self.assertIn("already_held", out["unchanged"])
        type, payload, _ = self.last()
        self.assertEqual((type, payload["reason_tag"], payload["via"], payload["attempt"]), ("proposal_rejected", "hold", "ui", 1))
        decide(self.db, self.made(round_id="c"), "drone_unavailable")
        self.assertEqual(self.one("SELECT status FROM fleet WHERE drone_id = 'D-1'")["status"], "maintenance")
        pid = self.made(round_id="d")
        for bad in (("other", "  "), ("launch", ""), ("skip", None)):
            self.refused("bad_decision", pid, *bad)
        decide(self.db, pid, "other", "the road is mined")
        self.assertEqual(self.last()[1]["reason_text"], "the road is mined")
        self.refused("unknown_proposal", 99999, "skip")
        self.refused("unknown_proposal", 1, "skip")  # an event, but not a proposal
        self.refused("unknown_proposal", [pid], "skip")  # a UI's JSON may hold anything

    def test_refused_flight_closes_the_proposal(self):
        pid = self.made()
        set_drone_status(self.db, "D-1", "maintenance")
        self.refused("drone_not_ready", pid, "approve", via="ui")
        type, payload, _ = self.last()
        self.assertEqual((type, payload["refusal"], payload["via"], payload["proposal"]["drone_id"]),
                         ("proposal_refused", "drone_not_ready", "ui", "D-1"))
        again = self.made(drone="D-2")  # the agent proposes again in the same round and attempt
        self.assertEqual([e["id"] for e in open_proposals(self.db)], [again])
        self.assertIn("flight_id", decide(self.db, again, "approve"))

    def test_clear_part_of_a_needs_clarification_request(self):
        save_request(self.db, R20)
        pid = self.made("R-20", state="needs_clarification", items={"tourniquet": 6})
        self.assertEqual(decide(self.db, pid, "approve")["new_request_id"], "R-20.1")
        save_request(self.db, {**R20, "id": "R-21"})
        pid = self.made("R-21", round_id="r2", state="needs_clarification", drone="D-2", items={"tourniquet": 2})
        save_request(self.db, {"id": "R-21", "status": "open", "unclear_items": []})  # answered while the card was open
        self.refused("not_needs_clarification", pid, "approve")
        self.assertEqual(self.last()[0], "proposal_refused")
        self.assertIsNone(self.one("SELECT 1 FROM requests WHERE id = 'R-21.1'"))
        save_request(self.db, {**R20, "id": "R-22"})
        pid = self.made("R-22", round_id="r3", state="needs_clarification", items={"tourniquet": 6})
        events = self.one("SELECT COUNT(*) FROM events")[0]
        self.refused("drone_not_ready", pid, "approve")  # D-1 flies R-20: the split made on the way is undone
        self.assertEqual(self.one("SELECT COUNT(*) FROM events")[0], events + 1)  # only the refusal is written
        self.assertEqual(self.state("R-22")["state"], "needs_clarification")
        self.assertIsNone(self.one("SELECT 1 FROM requests WHERE id = 'R-22.1'"))
        self.assertFalse(self.db.in_transaction)
        self.assertIsNone(verify_chain(self.db))

    def test_cli_decides_as_the_ui(self):
        pid = self.made()

        def run(body):
            env = {**os.environ, "BHL_DB_PATH": str(Path(self.dir.name) / "bhl.db")}
            done = subprocess.run([sys.executable, "-m", "store", "decide"], input=body, capture_output=True, text=True,
                                  cwd=HERE.parent, env=env, check=True)
            return json.loads(done.stdout)

        self.assertEqual(run("not json"), {"error": "bad_json"})
        self.assertEqual(run("[1]"), {"error": "bad_json"})
        self.assertEqual(run(json.dumps({"proposal_id": pid, "decision": "fly"}))["error"], "bad_decision")
        out = run(json.dumps({"proposal_id": pid, "decision": "approve"}))
        self.assertEqual((out["ok"], out["flight_id"]), (True, "F-1"))
        self.assertEqual(self.last()[1]["via"], "ui")
        self.assertEqual(run(json.dumps({"proposal_id": pid, "decision": "skip"}))["error"], "already_decided")


    # #85: approve with the operator's changes ------------------------------------------

    def test_approve_with_a_smaller_load(self):
        pid = self.made(items={"tourniquet": 4, "water_l": 2})
        out = decide(self.db, pid, "approve", via="ui", changes={"items": {"tourniquet": 2}, "drone_id": "D-2"})
        type, payload, flight_id = self.last()
        self.assertEqual((type, flight_id), ("proposal_approved", out["flight_id"]))
        self.assertEqual((payload["edited"], payload["drone_id"], payload["items"]), (True, "D-2", {"tourniquet": 2}))
        self.assertEqual(payload["original"], {"drone_id": "D-1", "spool_type_id": "spool-10km",
                                               "items": {"tourniquet": 4, "water_l": 2}})
        self.assertEqual(dict(self.db.execute("SELECT sku, loaded FROM flight_cargo WHERE flight_id = ?", (flight_id,)).fetchall()),
                         {"tourniquet": 2})
        flight = self.one("SELECT status, drone_id FROM flights WHERE flight_id = ?", flight_id)
        self.assertEqual((flight["status"], flight["drone_id"]), ("approved", "D-2"))  # the simulator flies it

    def test_edit_to_a_drone_in_maintenance_is_refused(self):
        set_drone_status(self.db, "D-2", "maintenance")
        pid = self.made()
        self.refused("drone_not_ready", pid, "approve", changes={"drone_id": "D-2"})
        type, payload, _ = self.last()
        self.assertEqual((type, payload["refusal"], payload["changes"]), ("proposal_refused", "drone_not_ready", {"drone_id": "D-2"}))
        self.assertEqual(open_proposals(self.db), [])
        self.assertIsNone(self.one("SELECT 1 FROM flights"))

    def test_changes_need_approve_and_empty_means_unedited(self):
        pid = self.made()
        self.refused("bad_decision", pid, "skip", changes={"drone_id": "D-2"})
        self.refused("bad_decision", pid, "approve", changes={"colour": "red"})
        self.refused("bad_decision", pid, "approve", changes={"items": [1]})
        self.refused("bad_decision", pid, "approve", changes=["x"])
        self.assertEqual(open_proposals(self.db)[0]["id"], pid)
        decide(self.db, pid, "approve", changes={})
        self.assertEqual(self.last()[1]["edited"], False)
        self.assertNotIn("original", self.last()[1])
        pid = self.made(round_id="r2", drone="D-2", items={"water_l": 1})
        decide(self.db, pid, "approve", changes={"drone_id": "D-2", "items": {"water_l": 1}})  # equal to the proposal
        self.assertEqual(self.last()[1]["edited"], False)

    def test_split_proposal_with_edited_clear_items(self):
        save_request(self.db, R20)
        pid = self.made("R-20", state="needs_clarification", items={"tourniquet": 6})
        out = decide(self.db, pid, "approve", changes={"items": {"tourniquet": 3}})
        self.assertEqual(out["new_request_id"], "R-20.1")
        self.assertEqual(self.last()[1]["items"], {"tourniquet": 3})

    def test_cli_decides_with_changes(self):
        pid = self.made(items={"tourniquet": 4})
        env = {**os.environ, "BHL_DB_PATH": str(Path(self.dir.name) / "bhl.db")}
        done = subprocess.run([sys.executable, "-m", "store", "decide"], text=True, capture_output=True, cwd=HERE.parent, env=env,
                              input=json.dumps({"proposal_id": pid, "decision": "approve", "changes": {"items": {"tourniquet": 1}}}))
        self.assertEqual(json.loads(done.stdout), {"ok": True, "flight_id": "F-1"})
        self.assertEqual(self.last()[1]["items"], {"tourniquet": 1})


class EditTest(StoreCase):
    """#84: the operator corrects, merges and cancels requests."""

    def setUp(self):
        super().setUp()
        self.db.execute("INSERT INTO inbox (id, text, received_at) VALUES (30, 'bandaj and water', '2026-12-05T16:40:00Z')")
        save_request(self.db, {"id": "R-30", "status": "needs_clarification", "sender": "Fir-1", "x_km": 1.0, "y_km": 2.0,
                               "location_source": "message", "clarification": "What is 'bandaj'?",
                               "items": [{"sku": "water_l", "requested": 2, "quote": "two litres"}]}, inbox_id=30)

    def snapshot(self):
        return [[tuple(r) for r in self.db.execute(f"SELECT * FROM {t}")]
                for t in ("requests", "request_items", "request_unclear_items", "request_messages")]

    def refused(self, reason, fn, *args, **kwargs):
        events, snapshot = self.one("SELECT COUNT(*) FROM events")[0], self.snapshot()
        with self.assertRaises(Refused) as e:
            fn(self.db, *args, **kwargs)
        self.assertEqual(e.exception.reason, reason)
        self.assertEqual(self.one("SELECT COUNT(*) FROM events")[0], events)
        self.assertEqual(self.snapshot(), snapshot)  # nothing written
        self.assertFalse(self.db.in_transaction)
        return e.exception.detail

    def last(self):
        e = self.one("SELECT * FROM events ORDER BY id DESC LIMIT 1")
        return e["type"], json.loads(e["payload"])

    def test_edit_answers_the_question(self):
        out = edit_request(self.db, "R-30", {"items": [{"sku": "bandage", "quantity": 4}, {"sku": "water_l", "quantity": 2}]},
                           reason_text="bandaj = bandage")
        self.assertEqual(out, {"request_id": "R-30", "state": "open"})
        self.assertIsNone(self.one("SELECT clarification FROM requests WHERE id = 'R-30'")[0])
        kind, p = self.last()
        self.assertEqual((kind, p["source"], p["via"], p["changed"], p["reason_text"]),
                         ("request_updated", "operator", "ui", ["items"], "bandaj = bandage"))
        self.assertEqual(p["before"]["clarification"], "What is 'bandaj'?")
        self.assertEqual(p["request"]["status"], "open")
        quotes = dict(self.db.execute("SELECT sku, quote FROM request_items WHERE request_id = 'R-30'").fetchall())
        self.assertEqual(quotes, {"bandage": "entered by operator", "water_l": "two litres"})  # unchanged keeps its quote
        self.assertEqual(self.one("SELECT COUNT(*) FROM events WHERE request_id = 'R-30' AND type = 'request_updated'")[0], 1)
        self.assertIsNone(verify_chain(self.db))

    def test_place_and_derived_question(self):
        save_request(self.db, {"id": "R-31", "status": "needs_clarification", "clarification": "Where are you?",
                               "items": [{"sku": "water_l", "requested": 1, "quote": "q"}]})
        edit_request(self.db, "R-31", {})
        row = self.one("SELECT * FROM requests WHERE id = 'R-31'")
        self.assertEqual((row["status"], row["clarification"]), ("needs_clarification", "Where are you?"))
        self.assertEqual(self.last()[1]["changed"], [])
        out = edit_request(self.db, "R-31", {"place": {"x_km": 3, "y_km": 4.5, "note": "by the road"}, "casualties": 1})
        self.assertEqual(out["state"], "open")
        row = self.one("SELECT * FROM requests WHERE id = 'R-31'")
        self.assertEqual((row["x_km"], row["y_km"], row["location_source"], row["location_note"], row["casualties"],
                          row["casualties_quote"], row["clarification"]),
                         (3, 4.5, "operator", "by the road", 1, "entered by operator", None))
        self.assertEqual(self.last()[1]["changed"], ["place", "casualties"])
        for bad in ({"x_km": 1}, {"x_km": 1, "y_km": float("nan")}, {"x_km": "1", "y_km": 2}, "here", None):
            self.refused("bad_location", edit_request, "R-31", {"place": bad})
        self.refused("bad_casualties", edit_request, "R-31", {"casualties": -1})
        self.refused("bad_casualties", edit_request, "R-31", {"casualties": True})
        self.refused("bad_changes", edit_request, "R-31", {"nonsense": 1})

    def test_item_without_quantity_stays_unclear_and_can_be_split(self):
        out = edit_request(self.db, "R-30", {"items": [{"sku": "water_l", "quantity": 2}, {"sku": "bandage", "quantity": None}]})
        self.assertEqual(out["state"], "needs_clarification")
        self.assertEqual(self.one("SELECT clarification FROM requests WHERE id = 'R-30'")[0],
                         "What quantity is needed for bandage?")
        self.assertEqual(split_and_approve(self.db, "R-30", "D-1", "spool-10km", {"water_l": 2})["new_request_id"], "R-30.1")

    def test_refusals_of_items(self):
        for items, reason in (([], "bad_items"), ("x", "bad_items"), ([{"sku": "nope", "quantity": 1}], "unknown_sku"),
                              ([{"sku": "water_l", "quantity": 1}] * 2, "item_twice"),
                              ([{"sku": "water_l", "quantity": 0}], "bad_quantity"),
                              ([{"sku": "water_l", "quantity": 1.5}], "bad_quantity")):
            self.refused(reason, edit_request, "R-30", {"items": items})
        self.refused("unknown_request", edit_request, "R-99", {})

    def test_below_sent(self):
        approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 4})
        report_flight(self.db, {"flight_id": "F-1", "outcome": "delivered", "dropped": [{"sku": "tourniquet", "qty": 4}]})
        approve_flight(self.db, "R-12", "D-2", "spool-10km", {"water_l": 1})  # in the air
        water = {"sku": "water_l", "quantity": 4}
        self.assertEqual(self.refused("below_sent", edit_request, "R-12", {"items": [{"sku": "tourniquet", "quantity": 2}, water]}),
                         "tourniquet: 2 < 4 sent")
        self.refused("below_sent", edit_request, "R-12", {"items": [water]})  # removed
        self.refused("below_sent", edit_request, "R-12", {"items": [{"sku": "tourniquet", "quantity": None}, water]})
        self.refused("below_sent", edit_request, "R-12", {"items": [{"sku": "tourniquet", "quantity": 4}, {"sku": "water_l", "quantity": None}]})
        out = edit_request(self.db, "R-12", {"items": [{"sku": "tourniquet", "quantity": 4}, {"sku": "water_l", "quantity": 1}]})
        self.assertEqual(out["state"], "in_progress")

    def test_place_change_leaves_the_flight_where_it_was(self):
        approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 2})
        edit_request(self.db, "R-12", {"place": {"x_km": 9, "y_km": 9}})
        f = self.one("SELECT dest_x_km, dest_y_km FROM flights WHERE flight_id = 'F-1'")
        self.assertEqual((f[0], f[1]), (4.2, 6.1))
        self.assertEqual(self.one("SELECT x_km FROM requests WHERE id = 'R-12'")[0], 9)

    def test_edit_a_held_request_keeps_the_hold(self):
        hold_request(self.db, "R-12", "wait")
        edit_request(self.db, "R-12", {"casualties": 5})
        self.assertTrue(self.state()["held"])

    def test_merge(self):
        self.db.execute("INSERT INTO inbox (id, text, received_at) VALUES (31, 'again', '2026-12-05T16:50:00Z')")
        save_request(self.db, {"id": "R-31", "status": "needs_clarification", "sender": "Birch-2", "casualties": 3,
                               "casualties_quote": "three", "clarification": "Possible repeat of R-12 (5 min ago). Confirm?",
                               "items": [{"sku": "water_l", "requested": 6, "quote": "six water"}],
                               "unclear_items": [{"sku": "tourniquet", "quote": "some", "question": "How many tourniquets?"},
                                                 {"sku": "bandage", "quote": "some", "question": "How many bandages?"}]},
                     inbox_id=31)
        self.assertEqual(merge_request(self.db, "R-31", "R-12"), {"request_id": "R-12", "state": "needs_clarification"})
        items = dict(self.db.execute("SELECT sku, requested FROM request_items WHERE request_id = 'R-12'").fetchall())
        self.assertEqual(items, {"tourniquet": 6, "water_l": 6})  # a stated quantity replaces, a known one is kept
        self.assertEqual([r[0] for r in self.db.execute("SELECT sku FROM request_unclear_items WHERE request_id = 'R-12'")],
                         ["bandage"])
        row = self.one("SELECT status, clarification, casualties FROM requests WHERE id = 'R-12'")
        self.assertEqual(tuple(row), ("needs_clarification", "How many bandages?", 2))  # R-12 keeps its own casualties
        self.assertEqual(sorted(r[0] for r in self.db.execute("SELECT inbox_id FROM request_messages WHERE request_id = 'R-12'")),
                         [14, 31])
        s = self.state("R-31")
        self.assertEqual((s["state"], s["cancelled"]), ("closed", 1))
        gone = self.one("SELECT cancelled_reason, merged_into FROM requests WHERE id = 'R-31'")
        self.assertEqual((gone[0], gone[1]), ("merged into R-12", "R-12"))
        tail = self.db.execute("SELECT type, request_id, payload FROM events ORDER BY id DESC LIMIT 2").fetchall()
        self.assertEqual([(t["type"], t["request_id"]) for t in reversed(tail)],
                         [("request_updated", "R-12"), ("request_cancelled", "R-31")])
        updated, cancelled = json.loads(tail[1]["payload"]), json.loads(tail[0]["payload"])
        self.assertEqual((updated["merged_from"], updated["source"], updated["changed"]), ("R-31", "operator", ["items"]))
        self.assertEqual((cancelled["merged_into"], cancelled["via"]), ("R-12", "ui"))
        self.assertIsNone(verify_chain(self.db))

    def test_merge_fills_a_missing_place_and_refuses(self):
        save_request(self.db, {"id": "R-31", "status": "needs_clarification", "x_km": 7, "y_km": 8, "location_source": "message",
                               "items": [{"sku": "water_l", "requested": 1, "quote": "q"}]})
        save_request(self.db, {"id": "R-32", "status": "needs_clarification", "clarification": "Where are you?",
                               "items": [{"sku": "water_l", "requested": 1, "quote": "q"}]})
        merge_request(self.db, "R-31", "R-32")
        self.assertEqual(tuple(self.one("SELECT x_km, y_km, status FROM requests WHERE id = 'R-32'")), (7, 8, "open"))
        self.refused("same_request", merge_request, "R-12", "R-12")
        self.refused("unknown_request", merge_request, "R-12", "R-99")
        self.refused("unknown_request", merge_request, "R-99", "R-12")
        self.refused("request_closed", merge_request, "R-12", "R-31")  # merged away already
        self.refused("request_closed", merge_request, "R-31", "R-12")
        save_request(self.db, {"id": "R-33", "status": "open", "x_km": 1, "y_km": 1,
                               "items": [{"sku": "water_l", "requested": 1, "quote": "q"}]})
        approve_flight(self.db, "R-33", "D-1", "spool-10km", {"water_l": 1})
        self.refused("merge_in_flight", merge_request, "R-33", "R-12")
        approve_flight(self.db, "R-12", "D-2", "spool-10km", {"tourniquet": 5})
        save_request(self.db, {"id": "R-34", "status": "open", "x_km": 1, "y_km": 1,
                               "items": [{"sku": "tourniquet", "requested": 2, "quote": "q"}]})
        self.refused("below_sent", merge_request, "R-34", "R-12")

    def test_cancel(self):
        approve_flight(self.db, "R-12", "D-1", "spool-10km", {"tourniquet": 2})
        self.refused("cancel_in_flight", cancel_request, "R-12", "wrong")
        self.refused("bad_reason", cancel_request, "R-30", "  ")
        self.refused("unknown_request", cancel_request, "R-99", "x")
        hold_request(self.db, "R-30", "wait")
        self.assertEqual(cancel_request(self.db, "R-30", "duplicate of R-6"), {})
        self.assertEqual(self.last(), ("request_cancelled", {"reason_text": "duplicate of R-6", "via": "ui", "merged_into": None}))
        s = self.state("R-30")
        self.assertEqual((s["state"], s["cancelled"], s["held"]), ("closed", 1, 1))
        self.assertIsNone(self.one("SELECT 1 FROM v_request_state WHERE request_id = 'R-30' AND state != 'closed'"))
        self.refused("request_closed", cancel_request, "R-30", "again")
        self.refused("request_closed", edit_request, "R-30", {})
        self.assertIsNone(verify_chain(self.db))

    def test_cli(self):
        env = {**os.environ, "BHL_DB_PATH": str(Path(self.dir.name) / "bhl.db")}

        def run(body):
            done = subprocess.run([sys.executable, "-m", "store", "edit-request"], input=body, capture_output=True, text=True,
                                  cwd=HERE.parent, env=env, check=True)
            return json.loads(done.stdout)

        self.assertEqual(run("nope"), {"error": "bad_json"})
        self.assertEqual(run("[1]"), {"error": "bad_json"})
        self.assertEqual(run(json.dumps({"action": "burn", "request_id": "R-30"})), {"error": "bad_action"})
        out = run(json.dumps({"action": "edit", "request_id": "R-30", "reason_text": "bandaj = bandage",
                              "changes": {"items": [{"sku": "bandage", "quantity": 4}]}}))
        self.assertEqual(out, {"ok": True, "request_id": "R-30", "state": "open"})
        self.assertEqual(run(json.dumps({"action": "edit", "request_id": "R-30", "changes": {"casualties": -2}}))["error"],
                         "bad_casualties")
        self.assertEqual(run(json.dumps({"action": "merge", "request_id": "R-30", "into": "R-12"})),
                         {"ok": True, "request_id": "R-12", "state": "open"})
        self.assertEqual(run(json.dumps({"action": "cancel", "request_id": "R-12", "reason_text": "duplicate of R-6"})),
                         {"ok": True, "request_id": "R-12"})
        self.assertEqual(run(json.dumps({"action": "cancel", "request_id": "R-12", "reason_text": "x"}))["error"], "request_closed")
        self.assertEqual(self.last()[1]["via"], "ui")


class MigrationTest(unittest.TestCase):
    def test_init_adds_columns_and_rebuilds_the_view_of_an_old_file(self):
        db = connect(":memory:")
        db.executescript((HERE / "kb_stub.sql").read_text())
        schema = (HERE.parent / "store" / "schema.sql").read_text(encoding="utf-8")
        new = ("split_from", "cancelled_at", "cancelled_reason", "merged_into")
        old = "\n".join(l for l in schema.splitlines()
                        if not l.lstrip().startswith(new) and "cancelled_at IS NOT NULL" not in l)
        db.executescript(old)
        columns = lambda: {r["name"] for r in db.execute("PRAGMA table_info(requests)")}
        view = lambda: [r[1] for r in db.execute("PRAGMA table_info(v_request_state)")]
        self.assertTrue(columns().isdisjoint(new))
        self.assertNotIn("cancelled", view())
        init_db(db)
        init_db(db)
        self.assertTrue(set(new) <= columns())
        self.assertIn("cancelled", view())


if __name__ == "__main__":
    unittest.main()

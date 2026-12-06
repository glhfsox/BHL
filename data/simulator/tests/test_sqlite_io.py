"""Store adapter against a real temp store (same setup as data/store/tests)."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from sim.clock import VirtualClock
from sim.engine import Simulator
from sim.policies import ScriptedPolicy
from sim.sqlite_io import StoreEmitter, poll_approved, run_sqlite, store

STORE_DIR = Path(__file__).resolve().parents[2] / "store"
SEED = json.loads((STORE_DIR / "seed" / "demo.json").read_text())
KB_STUB = STORE_DIR / "tests" / "kb_stub.sql"

R12 = {"id": "R-12", "status": "open", "sender": "Birch-2", "x_km": 4.2, "y_km": 6.1,
       "location_source": "landmark", "location_note": "near the tree line", "casualties": 2,
       "items": [{"sku": "tourniquet", "requested": 6, "quote": "need six tourniquets"},
                 {"sku": "water_l", "requested": 4, "quote": "four litres of water"}]}
CARGO = {"tourniquet": 4, "water_l": 2}


class SqliteIOTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = store.connect(Path(self.dir.name) / "bhl.db")
        self.db.executescript(KB_STUB.read_text())
        store.init_db(self.db)
        store.seed(self.db, SEED)
        store.save_request(self.db, R12)
        self.fid = store.approve_flight(self.db, "R-12", "D-3", "spool-10km", CARGO)

    def tearDown(self):
        self.db.close()
        self.dir.cleanup()

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def fly(self, rule):
        """Run the adapter loop with one scripted outcome until the flight ends; return stderr."""
        clock = VirtualClock()
        sim = Simulator(ScriptedPolicy([{"match": {"flight_id": self.fid}, **rule}]), clock, StoreEmitter(self.db))
        passes = []

        def stop():
            passes.append(1)
            return len(passes) > 1 and sim.pending == 0 or len(passes) > 1000

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            run_sqlite(self.db, sim, clock, poll=1, stop=stop)
        self.assertLess(len(passes), 1000, "loop never finished")
        return err.getvalue()

    def event_types(self):
        return [r["type"] for r in self.db.execute("SELECT type FROM events WHERE flight_id = ? ORDER BY id", (self.fid,))]

    def test_poll_reads_speed_cargo_and_destination_and_never_resubmits(self):
        self.db.execute("UPDATE drone_types SET speed_kmh = 90 WHERE type_id = 'fpv-fiber-10'")
        seen = set()
        [f] = poll_approved(self.db, seen)
        self.assertEqual((f.flight_id, f.request_id, f.drone_id, f.speed_kmh), (self.fid, "R-12", "D-3", 90))
        self.assertAlmostEqual(f.distance_km, 7.406, places=3)
        self.assertEqual(sorted(f.cargo, key=lambda c: c["sku"]),
                         [{"sku": "tourniquet", "qty": 4}, {"sku": "water_l", "qty": 2}])
        self.assertEqual(f.destination, {"x_km": 4.2, "y_km": 6.1})
        self.assertEqual(poll_approved(self.db, seen), [])

    def test_bad_flight_is_skipped_once(self):
        self.db.execute("UPDATE flights SET distance_km = 0 WHERE flight_id = ?", (self.fid,))
        seen, err = set(), io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(poll_approved(self.db, seen), [])
            self.assertEqual(poll_approved(self.db, seen), [])
        self.assertEqual(err.getvalue().count(self.fid), 1)

    def test_delivered(self):
        self.assertEqual(self.fly({"outcome": "delivered"}), "")
        f = self.one("SELECT status, report_source, expected_min FROM flights WHERE flight_id = ?", self.fid)
        self.assertEqual((f["status"], f["report_source"]), ("delivered", "simulator"))
        self.assertAlmostEqual(f["expected_min"], 7.41, places=2)
        self.assertEqual(self.one("SELECT status FROM fleet WHERE drone_id = 'D-3'")["status"], "ready")
        needs = {r["sku"]: r["delivered"] for r in self.db.execute("SELECT sku, delivered FROM v_item_needs WHERE request_id = 'R-12'")}
        self.assertEqual(needs, CARGO)
        self.assertEqual(self.event_types(), ["proposal_approved", "flight_in_flight", "flight_report"])
        self.assertIsNone(store.verify_chain(self.db))

    def test_lost(self):
        self.assertEqual(self.fly({"outcome": "lost", "cause": "fiber_break", "at_fraction": 0.5}), "")
        d = self.one("SELECT status, status_reason FROM fleet WHERE drone_id = 'D-3'")
        self.assertEqual((d["status"], d["status_reason"]), ("lost", "fiber_break"))
        f = self.one("SELECT status, at_km FROM flights WHERE flight_id = ?", self.fid)
        self.assertEqual(f["status"], "lost")
        self.assertAlmostEqual(f["at_km"], 3.7, places=1)
        self.assertEqual(self.one("SELECT lost FROM v_stock WHERE sku = 'tourniquet'")["lost"], 4)
        self.assertEqual(self.one("SELECT delivered FROM v_item_needs WHERE sku = 'tourniquet'")["delivered"], 0)
        self.assertIsNone(store.verify_chain(self.db))

    def test_no_report_becomes_overdue(self):
        self.assertEqual(self.fly({"outcome": "no_report"}), "")
        self.assertEqual(self.one("SELECT status FROM flights WHERE flight_id = ?", self.fid)["status"], "overdue")
        self.assertEqual(self.event_types()[-1], "flight_overdue")
        self.assertIsNone(store.verify_chain(self.db))

    def test_operator_report_first_then_simulator_report_is_refused_not_a_crash(self):
        clock = VirtualClock()
        sim = Simulator(ScriptedPolicy([]), clock, StoreEmitter(self.db))
        for f in poll_approved(self.db, set()):
            sim.submit(f)  # flight_in_flight → store
        store.report_flight(self.db, {"flight_id": self.fid, "outcome": "returned", "cause": "wind",
                                      "dropped": [], "at_km": 2.0, "source": "operator"})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            sim.run_until_idle()  # simulator's own report reaches StoreEmitter
        self.assertIn("already_reported", err.getvalue())
        f = self.one("SELECT status, report_source FROM flights WHERE flight_id = ?", self.fid)
        self.assertEqual((f["status"], f["report_source"]), ("returned", "operator"))
        self.assertEqual(self.event_types().count("flight_report"), 1)
        self.assertIsNone(store.verify_chain(self.db))

    def test_echo_writes_jsonl(self):
        out = io.StringIO()
        StoreEmitter(self.db, echo=True, out=out)({"type": "flight_in_flight", "flight_id": self.fid, "expected_min": 7.4})
        self.assertEqual(json.loads(out.getvalue())["flight_id"], self.fid)
        self.assertEqual(self.one("SELECT status FROM flights WHERE flight_id = ?", self.fid)["status"], "in_flight")


if __name__ == "__main__":
    unittest.main()

import unittest
from sim.model import Flight, Decision, NO_REPORT
from sim.clock import VirtualClock
from sim.engine import Simulator
from sim.policies import RandomPolicy


class SimplePolicy:
    """Simple policy for testing."""

    def __init__(self, decision):
        self.decision = decision

    def decide(self, flight, ctx):
        return self.decision


class TestVirtualClock(unittest.TestCase):
    def test_initial_time_is_zero(self):
        """Clock starts at 0.0 minutes."""
        clock = VirtualClock()
        self.assertEqual(clock.now(), 0.0)

    def test_sleep_until_advances_time(self):
        """sleep_until advances clock to specified time."""
        clock = VirtualClock()
        clock.sleep_until(5.0)
        self.assertEqual(clock.now(), 5.0)

    def test_sleep_until_max_behavior(self):
        """sleep_until takes max of current and target."""
        clock = VirtualClock()
        clock.sleep_until(5.0)
        clock.sleep_until(3.0)
        self.assertEqual(clock.now(), 5.0)

    def test_iso_format(self):
        """ISO format is correct."""
        clock = VirtualClock()
        iso = clock.iso(0)
        self.assertEqual(iso, "2026-12-05T16:00:00Z")

        iso = clock.iso(6)
        self.assertEqual(iso, "2026-12-05T16:06:00Z")

        iso = clock.iso(60)
        self.assertEqual(iso, "2026-12-05T17:00:00Z")


class TestSimulator(unittest.TestCase):
    def test_delivered_flight_6km_at_60kmh(self):
        """Delivered flight of 6 km at 60 km/h reports at 6.0 min with dropped == full cargo."""
        flight = Flight(
            flight_id="F-1",
            request_id="R-1",
            drone_id="D-1",
            distance_km=6,
            speed_kmh=60,
            cargo=({"sku": "item1", "qty": 10},),
        )

        events = []
        clock = VirtualClock()
        policy = SimplePolicy(Decision(outcome="delivered"))
        sim = Simulator(policy, clock, events.append)

        sim.submit(flight)
        sim.run_until_idle()

        # Find flight_report event
        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 1)

        report = reports[0]
        self.assertAlmostEqual(
            self._extract_minutes(report["reported_at"], clock), 6.0, places=1
        )
        self.assertEqual(report["at_km"], 6.0)
        self.assertEqual(
            report["dropped"], [{"sku": "item1", "qty": 10}]
        )

    def test_lost_at_fraction_0_5(self):
        """Lost at at_fraction 0.5 reports earlier with at_km 3.0 and dropped []."""
        flight = Flight(
            flight_id="F-1",
            request_id="R-1",
            drone_id="D-1",
            distance_km=6,
            speed_kmh=60,
            cargo=({"sku": "item1", "qty": 10},),
        )

        events = []
        clock = VirtualClock()
        policy = SimplePolicy(
            Decision(outcome="lost", cause="fiber_break", at_fraction=0.5)
        )
        sim = Simulator(policy, clock, events.append)

        sim.submit(flight)
        sim.run_until_idle()

        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 1)

        report = reports[0]
        # Lost at 0.5 distance reports at 0.5 * 6 = 3.0 minutes
        self.assertAlmostEqual(
            self._extract_minutes(report["reported_at"], clock), 3.0, places=1
        )
        self.assertEqual(report["at_km"], 3.0)
        self.assertEqual(report["dropped"], [])

    def test_returned_reports_at_2_at_fraction(self):
        """Returned reports at 2*at_fraction*one_way."""
        flight = Flight(
            flight_id="F-1",
            request_id="R-1",
            drone_id="D-1",
            distance_km=6,
            speed_kmh=60,
            cargo=({"sku": "item1", "qty": 10},),
        )

        events = []
        clock = VirtualClock()
        policy = SimplePolicy(
            Decision(outcome="returned", cause="wind", at_fraction=0.4)
        )
        sim = Simulator(policy, clock, events.append)

        sim.submit(flight)
        sim.run_until_idle()

        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 1)

        report = reports[0]
        # Returned at 0.4 distance reports at 2 * 0.4 * 6 = 4.8 minutes
        self.assertAlmostEqual(
            self._extract_minutes(report["reported_at"], clock), 4.8, places=1
        )

    def test_no_report_emits_overdue(self):
        """NO_REPORT emits flight_overdue exactly at 2*one_way and no flight_report."""
        flight = Flight(
            flight_id="F-1",
            request_id="R-1",
            drone_id="D-1",
            distance_km=6,
            speed_kmh=60,
            cargo=({"sku": "item1", "qty": 10},),
        )

        events = []
        clock = VirtualClock()
        policy = SimplePolicy(Decision(outcome=NO_REPORT))
        sim = Simulator(policy, clock, events.append)

        sim.submit(flight)
        sim.run_until_idle()

        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 0)

        overdues = [e for e in events if e["type"] == "flight_overdue"]
        self.assertEqual(len(overdues), 1)

        overdue = overdues[0]
        # NO_REPORT at 2 * 6 = 12 minutes
        self.assertAlmostEqual(
            self._extract_minutes(overdue["at"], clock), 12.0, places=1
        )

    def test_events_in_due_order(self):
        """Events from two flights come out in due order."""
        flight1 = Flight(
            flight_id="F-1",
            request_id="R-1",
            drone_id="D-1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        flight2 = Flight(
            flight_id="F-2",
            request_id="R-2",
            drone_id="D-1",
            distance_km=4,
            speed_kmh=60,
            cargo=(),
        )

        events = []
        clock = VirtualClock()
        policy = SimplePolicy(Decision(outcome="delivered"))
        sim = Simulator(policy, clock, events.append)

        sim.submit(flight1)  # Will report at 10 minutes
        sim.submit(flight2)  # Will report at 4 minutes

        sim.run_until_idle()

        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 2)

        # First report should be from flight2 (4 min), second from flight1 (10 min)
        self.assertEqual(reports[0]["flight_id"], "F-2")
        self.assertEqual(reports[1]["flight_id"], "F-1")

    def test_deterministic_run(self):
        """Running the same setup twice gives identical event lists."""
        def run_scenario():
            events = []
            clock = VirtualClock()
            policy = RandomPolicy(seed=42)
            sim = Simulator(policy, clock, events.append)

            for i in range(5):
                flight = Flight(
                    flight_id=f"F-{i}",
                    request_id=f"R-{i}",
                    drone_id="D-1",
                    distance_km=10,
                    speed_kmh=60,
                    cargo=(),
                )
                sim.submit(flight)

            sim.run_until_idle()
            return events

        events1 = run_scenario()
        events2 = run_scenario()

        self.assertEqual(len(events1), len(events2))
        for e1, e2 in zip(events1, events2):
            self.assertEqual(e1, e2)

    def test_advance_to(self):
        """advance_to processes events due before t and sets now to t."""
        flight = Flight(
            flight_id="F-1",
            request_id="R-1",
            drone_id="D-1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        events = []
        clock = VirtualClock()
        policy = SimplePolicy(Decision(outcome="delivered"))
        sim = Simulator(policy, clock, events.append)

        sim.submit(flight)
        sim.advance_to(5.0)

        # No reports yet (due at 10 minutes)
        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 0)
        self.assertEqual(clock.now(), 5.0)

        sim.advance_to(10.0)

        # Now report should be there
        reports = [e for e in events if e["type"] == "flight_report"]
        self.assertEqual(len(reports), 1)
        self.assertEqual(clock.now(), 10.0)

    def test_flight_from_dict_rejects_missing_keys(self):
        """Flight.from_dict rejects missing keys."""
        incomplete_dict = {
            "flight_id": "F-1",
            "request_id": "R-1",
            # Missing drone_id
            "distance_km": 10,
            "speed_kmh": 60,
            "cargo": [],
        }

        with self.assertRaises(ValueError):
            Flight.from_dict(incomplete_dict)

    def test_flight_from_dict_rejects_non_positive_distance(self):
        """Flight.from_dict rejects non-positive distance."""
        flight_dict = {
            "flight_id": "F-1",
            "request_id": "R-1",
            "drone_id": "D-1",
            "distance_km": 0,
            "speed_kmh": 60,
            "cargo": [],
        }

        with self.assertRaises(ValueError):
            Flight.from_dict(flight_dict)

    def test_flight_from_dict_rejects_non_positive_speed(self):
        """Flight.from_dict rejects non-positive speed."""
        flight_dict = {
            "flight_id": "F-1",
            "request_id": "R-1",
            "drone_id": "D-1",
            "distance_km": 10,
            "speed_kmh": -5,
            "cargo": [],
        }

        with self.assertRaises(ValueError):
            Flight.from_dict(flight_dict)

    def _extract_minutes(self, iso_string, clock):
        """Extract minutes from ISO string based on clock start."""
        from datetime import datetime, timezone

        dt = datetime.fromisoformat(iso_string.replace("Z", "+00:00"))
        start_dt = clock.start
        diff = dt - start_dt
        return diff.total_seconds() / 60


if __name__ == "__main__":
    unittest.main()

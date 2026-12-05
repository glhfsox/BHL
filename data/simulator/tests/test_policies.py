import unittest
from sim.model import Flight, Decision, NO_REPORT, OUTCOMES
from sim.policies import RandomPolicy, ScriptedPolicy, DEFAULT_WEIGHTS, DEFAULT_CAUSES


class TestRandomPolicy(unittest.TestCase):
    def test_same_seed_identical_sequence(self):
        """Same seed produces identical decision sequence."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        policy1 = RandomPolicy(seed=42)
        policy2 = RandomPolicy(seed=42)

        decisions1 = []
        decisions2 = []
        for i in range(100):
            ctx = {"nth": i + 1, "now": 0}
            decisions1.append(policy1.decide(flight, ctx))
            decisions2.append(policy2.decide(flight, ctx))

        self.assertEqual(decisions1, decisions2)

    def test_weight_distribution(self):
        """Over 2000 decisions, outcome shares within ±0.03 of DEFAULT_WEIGHTS."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        policy = RandomPolicy(seed=42)
        counts = {outcome: 0 for outcome in DEFAULT_WEIGHTS}

        for i in range(2000):
            ctx = {"nth": i + 1, "now": 0}
            decision = policy.decide(flight, ctx)
            counts[decision.outcome] += 1

        total = sum(counts.values())
        for outcome, count in counts.items():
            actual_share = count / total
            expected_share = DEFAULT_WEIGHTS[outcome]
            self.assertAlmostEqual(actual_share, expected_share, delta=0.03)

    def test_lost_has_valid_cause_and_fraction(self):
        """Lost outcomes have valid cause and at_fraction in [0.1, 0.95]."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        policy = RandomPolicy(seed=42)
        for i in range(100):
            ctx = {"nth": i + 1, "now": 0}
            decision = policy.decide(flight, ctx)
            if decision.outcome == "lost":
                self.assertIn(decision.cause, DEFAULT_CAUSES["lost"])
                self.assertGreaterEqual(decision.at_fraction, 0.1)
                self.assertLessEqual(decision.at_fraction, 0.95)

    def test_returned_has_valid_cause_and_fraction(self):
        """Returned outcomes have valid cause and at_fraction in [0.1, 0.95]."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        policy = RandomPolicy(seed=42)
        for i in range(100):
            ctx = {"nth": i + 1, "now": 0}
            decision = policy.decide(flight, ctx)
            if decision.outcome == "returned":
                self.assertIn(decision.cause, DEFAULT_CAUSES["returned"])
                self.assertGreaterEqual(decision.at_fraction, 0.1)
                self.assertLessEqual(decision.at_fraction, 0.95)


class TestScriptedPolicy(unittest.TestCase):
    def test_match_by_flight_id(self):
        """Match rule by flight_id."""
        flight = Flight(
            flight_id="F-special",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = [
            {
                "match": {"flight_id": "F-special"},
                "outcome": "lost",
                "cause": "fiber_break",
                "at_fraction": 0.5,
            }
        ]
        policy = ScriptedPolicy(rules)

        ctx = {"nth": 1, "now": 0}
        decision = policy.decide(flight, ctx)

        self.assertEqual(decision.outcome, "lost")
        self.assertEqual(decision.cause, "fiber_break")
        self.assertEqual(decision.at_fraction, 0.5)

    def test_match_by_nth(self):
        """Match rule by nth (flight count)."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = [
            {
                "match": {"nth": 3},
                "outcome": "returned",
                "cause": "wind",
                "at_fraction": 0.3,
            }
        ]
        policy = ScriptedPolicy(rules)

        ctx = {"nth": 3, "now": 0}
        decision = policy.decide(flight, ctx)

        self.assertEqual(decision.outcome, "returned")

    def test_match_by_request_id(self):
        """Match rule by request_id."""
        flight = Flight(
            flight_id="F1",
            request_id="R-urgent",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = [
            {
                "match": {"request_id": "R-urgent"},
                "outcome": "delivered",
            }
        ]
        policy = ScriptedPolicy(rules)

        ctx = {"nth": 1, "now": 0}
        decision = policy.decide(flight, ctx)

        self.assertEqual(decision.outcome, "delivered")

    def test_match_by_drone_id(self):
        """Match rule by drone_id."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D-faulty",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = [
            {
                "match": {"drone_id": "D-faulty"},
                "outcome": "lost",
                "cause": "battery_failure",
                "at_fraction": 0.8,
            }
        ]
        policy = ScriptedPolicy(rules)

        ctx = {"nth": 1, "now": 0}
        decision = policy.decide(flight, ctx)

        self.assertEqual(decision.outcome, "lost")

    def test_match_by_destination(self):
        """Match rule by destination."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
            destination={"x_km": 1.5, "y_km": 2.5},
        )

        rules = [
            {
                "match": {"destination": {"x_km": 1.5, "y_km": 2.5}},
                "outcome": "delivered",
            }
        ]
        policy = ScriptedPolicy(rules)

        ctx = {"nth": 1, "now": 0}
        decision = policy.decide(flight, ctx)

        self.assertEqual(decision.outcome, "delivered")

    def test_times_rule_applied_twice_then_fallback(self):
        """'times': 2 rule applies twice then falls back."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = [
            {
                "match": {"flight_id": "F1"},
                "outcome": "lost",
                "cause": "fiber_break",
                "at_fraction": 0.5,
                "times": 2,
            }
        ]
        policy = ScriptedPolicy(rules, fallback="delivered")

        ctx = {"nth": 1, "now": 0}
        decision1 = policy.decide(flight, ctx)
        self.assertEqual(decision1.outcome, "lost")

        ctx = {"nth": 2, "now": 0}
        decision2 = policy.decide(flight, ctx)
        self.assertEqual(decision2.outcome, "lost")

        ctx = {"nth": 3, "now": 0}
        decision3 = policy.decide(flight, ctx)
        self.assertEqual(decision3.outcome, "delivered")

    def test_fallback_random_reproducible(self):
        """Fallback 'random' with seed is reproducible."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = []
        policy1 = ScriptedPolicy(rules, fallback="random", seed=42)
        policy2 = ScriptedPolicy(rules, fallback="random", seed=42)

        decisions1 = []
        decisions2 = []
        for i in range(10):
            ctx = {"nth": i + 1, "now": 0}
            decisions1.append(policy1.decide(flight, ctx))
            decisions2.append(policy2.decide(flight, ctx))

        self.assertEqual(decisions1, decisions2)

    def test_unknown_outcome_raises_error(self):
        """Unknown outcome raises ValueError."""
        rules = [
            {
                "match": {},
                "outcome": "invalid_outcome",
            }
        ]
        with self.assertRaises(ValueError):
            ScriptedPolicy(rules)

    def test_unknown_match_key_raises_error(self):
        """Unknown match key raises ValueError."""
        rules = [
            {
                "match": {"invalid_key": "value"},
                "outcome": "delivered",
            }
        ]
        with self.assertRaises(ValueError):
            ScriptedPolicy(rules)

    def test_empty_match_matches_everything(self):
        """Empty match {} matches everything."""
        flight = Flight(
            flight_id="F1",
            request_id="R1",
            drone_id="D1",
            distance_km=10,
            speed_kmh=60,
            cargo=(),
        )

        rules = [
            {
                "match": {},
                "outcome": "returned",
                "cause": "wind",
                "at_fraction": 0.4,
            }
        ]
        policy = ScriptedPolicy(rules)

        ctx = {"nth": 1, "now": 0}
        decision = policy.decide(flight, ctx)

        self.assertEqual(decision.outcome, "returned")


if __name__ == "__main__":
    unittest.main()

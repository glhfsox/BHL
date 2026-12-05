import unittest
from pathlib import Path
from sim.scenario import load_scenario, run_scenario, check_expect


class TestScenarios(unittest.TestCase):
    """Test all scenarios load and run correctly."""

    def test_all_scenarios_run(self):
        """Every scenarios/*.json runs and check_expect returns []."""
        scenarios_dir = Path(__file__).parent.parent / "scenarios"
        scenario_files = sorted(scenarios_dir.glob("*.json"))

        self.assertTrue(len(scenario_files) > 0, "No scenario files found")

        for scenario_file in scenario_files:
            with self.subTest(scenario=scenario_file.name):
                scenario = load_scenario(str(scenario_file))
                events = run_scenario(scenario)
                expect = scenario.get("expect", [])

                errors = check_expect(events, expect)
                self.assertEqual(
                    errors,
                    [],
                    f"Scenario {scenario_file.name} failed: {errors}"
                )

    def test_scenario_deterministic(self):
        """Running a scenario twice gives identical events."""
        scenarios_dir = Path(__file__).parent.parent / "scenarios"
        scenario_files = sorted(scenarios_dir.glob("*.json"))

        for scenario_file in scenario_files:
            with self.subTest(scenario=scenario_file.name):
                scenario = load_scenario(str(scenario_file))

                # Run twice
                events1 = run_scenario(scenario)
                events2 = run_scenario(scenario)

                # Compare
                self.assertEqual(len(events1), len(events2),
                    f"Event count mismatch in {scenario_file.name}")

                for i, (e1, e2) in enumerate(zip(events1, events2)):
                    self.assertEqual(e1, e2,
                        f"Event {i} differs in {scenario_file.name}")

    def test_check_expect_missing_flight(self):
        """check_expect reports error on missing flight."""
        events = [
            {"type": "flight_report", "flight_id": "F-1", "outcome": "delivered", "at_km": 10.0}
        ]
        expect = [
            {"flight_id": "F-999", "outcome": "delivered"}
        ]

        errors = check_expect(events, expect)
        self.assertTrue(len(errors) > 0, "Should report error for missing flight")
        self.assertTrue(any("F-999" in err for err in errors),
            "Error should mention missing flight_id")

    def test_check_expect_wrong_outcome(self):
        """check_expect reports error on wrong expected outcome."""
        events = [
            {"type": "flight_report", "flight_id": "F-1", "outcome": "delivered", "at_km": 10.0}
        ]
        expect = [
            {"flight_id": "F-1", "outcome": "lost"}
        ]

        errors = check_expect(events, expect)
        self.assertTrue(len(errors) > 0, "Should report error for outcome mismatch")
        self.assertTrue(any("lost" in err for err in errors),
            "Error should mention outcome mismatch")


if __name__ == "__main__":
    unittest.main()

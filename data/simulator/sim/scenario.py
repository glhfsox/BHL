import json
from sim.clock import VirtualClock
from sim.engine import Simulator
from sim.model import Flight, Decision
from sim.policies import ScriptedPolicy


def load_scenario(path: str) -> dict:
    """Load a scenario from a JSON file."""
    with open(path) as f:
        return json.load(f)


def run_scenario(scenario: dict, emit=None) -> list[dict]:
    """Run a scenario and return all events.

    Args:
        scenario: dict with keys name, description, seed, fallback, flights, outcomes, expect
        emit: optional callable(event) to forward events

    Returns:
        list of event dicts
    """
    events = []

    def collect_event(event):
        events.append(event)
        if emit:
            emit(event)

    clock = VirtualClock()
    policy = ScriptedPolicy(
        rules=scenario.get("outcomes", []),
        fallback=scenario.get("fallback", "delivered"),
        seed=scenario.get("seed")
    )
    sim = Simulator(policy=policy, clock=clock, emit=collect_event)

    # Sort flights by at_min
    flights = sorted(scenario.get("flights", []), key=lambda f: f.get("at_min", 0))

    for entry in flights:
        at_min = entry.get("at_min", 0)
        sim.advance_to(at_min)
        flight_dict = entry["flight"]
        flight = Flight.from_dict(flight_dict)
        sim.submit(flight)

    sim.run_until_idle()
    return events


def check_expect(events: list[dict], expect: list[dict]) -> list[str]:
    """Check expectations against events.

    Args:
        events: list of event dicts from run_scenario
        expect: list of expected entries

    Returns:
        list of error strings (empty if all pass)
    """
    errors = []

    for exp in expect:
        flight_id = exp.get("flight_id")
        event_type = exp.get("type", "flight_report")

        # Find matching event
        matching_event = None
        for event in events:
            if event.get("flight_id") == flight_id and event.get("type") == event_type:
                matching_event = event
                break

        if matching_event is None:
            errors.append(f"Missing event: type={event_type}, flight_id={flight_id}")
            continue

        # Check all expected fields (except type and flight_id which we already matched)
        for key, expected_value in exp.items():
            if key in ("flight_id", "type"):
                continue

            actual_value = matching_event.get(key)

            # Compare floats with tolerance
            if isinstance(expected_value, float) and isinstance(actual_value, float):
                if abs(actual_value - expected_value) > 0.01:
                    errors.append(
                        f"Mismatch: flight_id={flight_id}, {key}: "
                        f"expected {expected_value}, got {actual_value}"
                    )
            else:
                if actual_value != expected_value:
                    errors.append(
                        f"Mismatch: flight_id={flight_id}, {key}: "
                        f"expected {expected_value}, got {actual_value}"
                    )

    return errors

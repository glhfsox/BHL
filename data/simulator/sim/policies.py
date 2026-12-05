import random
from sim.model import Decision, NO_REPORT, OUTCOMES

DEFAULT_WEIGHTS = {
    "delivered": 0.78,
    "lost": 0.12,
    "returned": 0.08,
    "no_report": 0.02,
}

DEFAULT_CAUSES = {
    "lost": ["fiber_break", "shot_down", "battery_failure"],
    "returned": ["wind", "low_battery"],
    "no_report": ["signal_lost"],
}


class RandomPolicy:
    def __init__(self, seed: int | None = None, weights: dict | None = None, causes: dict | None = None):
        self.rng = random.Random(seed)
        self.weights = weights if weights is not None else DEFAULT_WEIGHTS
        self.causes = causes if causes is not None else DEFAULT_CAUSES

    def decide(self, flight, ctx) -> Decision:
        outcomes = list(self.weights.keys())
        weights = [self.weights[outcome] for outcome in outcomes]
        outcome = self.rng.choices(outcomes, weights=weights, k=1)[0]

        if outcome == "delivered":
            return Decision(outcome=outcome, cause=None, at_fraction=1.0)
        elif outcome == NO_REPORT:
            return Decision(outcome=outcome)
        else:  # lost or returned
            cause = self.rng.choice(self.causes[outcome])
            at_fraction = round(self.rng.uniform(0.1, 0.95), 2)
            return Decision(outcome=outcome, cause=cause, at_fraction=at_fraction)


MATCH_KEYS = {"nth", "flight_id", "drone_id", "request_id", "destination"}


class ScriptedPolicy:
    def __init__(self, rules: list[dict], fallback="delivered", seed: int | None = None):
        self.rules = rules
        self.fallback = fallback
        self.seed = seed
        self.rule_uses = {i: rule.get("times", float('inf')) for i, rule in enumerate(rules)}
        # Fail fast on a bad scenario instead of when the rule first fires
        for rule in rules:
            if rule.get("outcome") not in OUTCOMES + (NO_REPORT,):
                raise ValueError(f"Unknown outcome: {rule.get('outcome')}")
            unknown = set(rule.get("match", {})) - MATCH_KEYS
            if unknown:
                raise ValueError(f"Unknown match key: {sorted(unknown)[0]}")

        # Create fallback policy if needed
        if isinstance(fallback, str):
            if fallback == "delivered":
                self.fallback_policy = None
            elif fallback == "random":
                self.fallback_policy = RandomPolicy(seed=seed)
            else:
                raise ValueError(f"Unknown fallback: {fallback}")
        else:
            self.fallback_policy = fallback

    def decide(self, flight, ctx) -> Decision:
        # Try each rule in order
        for i, rule in enumerate(self.rules):
            # Check if rule has remaining uses
            if self.rule_uses[i] <= 0:
                continue

            # Check match criteria
            match = rule.get("match", {})
            if self._matches(flight, ctx, match):
                # Decrement uses
                self.rule_uses[i] -= 1

                # Build decision
                outcome = rule["outcome"]

                cause = rule.get("cause", None)
                at_fraction = rule.get("at_fraction", 1.0)
                dropped = rule.get("dropped", None)
                if dropped is not None:
                    dropped = tuple(dropped)

                return Decision(outcome=outcome, cause=cause, at_fraction=at_fraction, dropped=dropped)

        # No matching rule, use fallback
        if self.fallback_policy is None:
            # Fallback is "delivered"
            return Decision(outcome="delivered")
        else:
            # Fallback is a policy object
            return self.fallback_policy.decide(flight, ctx)

    def _matches(self, flight, ctx, match) -> bool:
        """Check if flight and context match the rule."""
        for key, value in match.items():
            if key == "nth":
                if ctx.get("nth") != value:
                    return False
            elif key == "flight_id":
                if flight.flight_id != value:
                    return False
            elif key == "drone_id":
                if flight.drone_id != value:
                    return False
            elif key == "request_id":
                if flight.request_id != value:
                    return False
            elif key == "destination":
                if flight.destination != value:
                    return False
            else:
                raise ValueError(f"Unknown match key: {key}")
        return True

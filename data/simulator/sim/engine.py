import heapq
from sim.model import Flight, Decision, Report, NO_REPORT
from sim.physics import one_way_minutes, report_minutes, at_km


class Simulator:
    def __init__(self, policy, clock, emit):
        self.policy = policy
        self.clock = clock
        self.emit = emit
        self.pending_events = []  # heap of (due, seq, event)
        self.seq = 0
        self.nth = 0  # number of flights submitted

    def submit(self, flight: Flight) -> None:
        """Submit a flight and emit in_flight event."""
        self.nth += 1
        now = self.clock.now()

        # Emit in_flight event
        one_way = one_way_minutes(flight)
        in_flight_event = {
            "type": "flight_in_flight",
            "flight_id": flight.flight_id,
            "request_id": flight.request_id,
            "drone_id": flight.drone_id,
            "at": self.clock.iso(now),
            "expected_min": round(one_way, 2),
        }
        self.emit(in_flight_event)

        # Get decision from policy
        ctx = {"nth": self.nth, "now": now}
        decision = self.policy.decide(flight, ctx)

        # Schedule event (report or overdue)
        if decision.reports:
            due = now + report_minutes(flight, decision)
            event = self._make_report_event(flight, decision, due)
            heapq.heappush(self.pending_events, (due, self.seq, event))
            self.seq += 1
        else:  # NO_REPORT
            due = now + 2 * one_way
            event = {
                "type": "flight_overdue",
                "flight_id": flight.flight_id,
                "request_id": flight.request_id,
                "drone_id": flight.drone_id,
                "at": self.clock.iso(due),
                "expected_min": round(one_way, 2),
            }
            heapq.heappush(self.pending_events, (due, self.seq, event))
            self.seq += 1

    def _make_report_event(self, flight: Flight, decision: Decision, due: float) -> dict:
        """Create a flight_report event."""
        # Determine dropped cargo
        if decision.dropped is None:
            if decision.outcome == "delivered":
                dropped = flight.cargo
            else:
                dropped = ()
        else:
            dropped = decision.dropped

        # Create report
        report = Report(
            flight_id=flight.flight_id,
            request_id=flight.request_id,
            drone_id=flight.drone_id,
            outcome=decision.outcome,
            cause=decision.cause,
            dropped=dropped,
            at_km=at_km(flight, decision),
            reported_at=self.clock.iso(due),
        )

        event = report.to_dict()
        event["type"] = "flight_report"
        return event

    def next_due(self) -> float | None:
        """Return the time of the next due event, or None."""
        if not self.pending_events:
            return None
        return self.pending_events[0][0]

    def tick(self) -> int:
        """Emit all scheduled events due <= clock.now()."""
        count = 0
        now = self.clock.now()
        while self.pending_events and self.pending_events[0][0] <= now:
            due, _, event = heapq.heappop(self.pending_events)
            self.emit(event)
            count += 1
        return count

    def run_until_idle(self) -> None:
        """Process all remaining events."""
        while self.next_due() is not None:
            self.clock.sleep_until(self.next_due())
            self.tick()

    def advance_to(self, t: float) -> None:
        """Process all events due <= t, then advance clock to t."""
        while self.next_due() is not None and self.next_due() <= t:
            due = self.next_due()
            self.clock.sleep_until(due)
            self.tick()
        self.clock.sleep_until(t)

    @property
    def pending(self) -> int:
        """Return count of pending events."""
        return len(self.pending_events)

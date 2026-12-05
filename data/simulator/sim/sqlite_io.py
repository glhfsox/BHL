"""Store adapter: approved flights come from the shared SQLite store, simulator
events go back through store.* functions (contracts/data/store.md)."""
import json
import sys
from pathlib import Path

_STORE = str(Path(__file__).resolve().parents[2] / "store")
if _STORE not in sys.path:
    sys.path.insert(0, _STORE)

import store  # noqa: E402
from sim.model import Flight  # noqa: E402

APPROVED_SQL = """
SELECT f.flight_id, f.request_id, f.drone_id, f.distance_km, f.dest_x_km, f.dest_y_km, t.speed_kmh
FROM flights f
JOIN fleet d USING (drone_id)
JOIN drone_types t ON t.type_id = d.type_id
WHERE f.status = 'approved'
ORDER BY f.approved_at, f.flight_id
"""


def poll_approved(db, seen):
    """Approved flights not in `seen`, as Flight objects. Every id returned or
    skipped is added to `seen`, so nothing is submitted (or logged) twice."""
    flights = []
    for row in db.execute(APPROVED_SQL).fetchall():
        fid = row["flight_id"]
        if fid in seen:
            continue
        seen.add(fid)
        cargo = [{"sku": c["sku"], "qty": c["loaded"]}
                 for c in db.execute("SELECT sku, loaded FROM flight_cargo WHERE flight_id = ? ORDER BY sku", (fid,))]
        try:
            flights.append(Flight.from_dict({
                "flight_id": fid, "request_id": row["request_id"], "drone_id": row["drone_id"],
                "distance_km": row["distance_km"], "speed_kmh": row["speed_kmh"], "cargo": cargo,
                "destination": {"x_km": row["dest_x_km"], "y_km": row["dest_y_km"]},
            }))
        except ValueError as e:
            print(f"sim: skipping {fid}: {e}", file=sys.stderr)
    return flights


class StoreEmitter:
    """The engine's `emit`: writes each event through store.* functions.
    Timestamps are left to the store (wall clock), so the event log stays in
    order with the agent's writes. A refused write (e.g. the operator already
    reported the flight) is one line on stderr, not a crash."""

    def __init__(self, db, echo=False, out=None):
        self.db = db
        self.echo = echo
        self.out = out

    def __call__(self, event):
        kind, fid = event["type"], event["flight_id"]
        try:
            if kind == "flight_in_flight":
                store.start_flight(self.db, fid, event["expected_min"])
            elif kind == "flight_report":
                store.report_flight(self.db, {
                    "flight_id": fid, "outcome": event["outcome"], "cause": event.get("cause"),
                    "dropped": [{"sku": d["sku"], "qty": d["qty"]} for d in event.get("dropped", ())],
                    "at_km": event.get("at_km"), "source": event.get("source", "simulator"),
                })
            elif kind == "flight_overdue":
                store.mark_overdue(self.db, fid)
        except store.Refused as e:
            print(f"sim: store refused {kind} for {fid}: {e}", file=sys.stderr)
        if self.echo:
            out = self.out or sys.stdout
            out.write(json.dumps(event) + "\n")
            out.flush()


def run_sqlite(db, sim, clock, poll, stop, speed=60.0):
    """Poll → submit new flights → emit due events → wait, until stop() is true.

    The wait is at most `poll` real seconds (= poll * speed / 60 simulated
    minutes) and ends early when the next event is due. With a VirtualClock
    each pass advances simulated time by that step, so tests run instantly."""
    seen = set()
    step = poll * speed / 60
    while not stop():
        for flight in poll_approved(db, seen):
            sim.submit(flight)
        sim.tick()
        wake = clock.now() + step
        due = sim.next_due()
        clock.sleep_until(wake if due is None else min(wake, due))

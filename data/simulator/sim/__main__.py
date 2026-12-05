import argparse
import sys
import threading
import queue
import json
import signal
from pathlib import Path

from sim.scenario import load_scenario, run_scenario, check_expect
from sim.io import read_flights, JsonlEmitter
from sim.clock import RealClock
from sim.engine import Simulator
from sim.policies import RandomPolicy, ScriptedPolicy


def cmd_scenario(args):
    """Run scenario(s) and print events as JSONL."""
    any_failed = False

    for path in args.paths:
        scenario = load_scenario(path)
        name = scenario.get("name", Path(path).stem)

        emitter = JsonlEmitter(sys.stdout)
        events = run_scenario(scenario, emit=emitter)

        # Check expectations
        expect = scenario.get("expect", [])
        errors = check_expect(events, expect)

        if errors:
            any_failed = True
            print(f"expect FAILED: {name}", file=sys.stderr)
            for error in errors:
                print(f"  {error}", file=sys.stderr)
        else:
            print(f"expect OK: {name}", file=sys.stderr)

    sys.exit(1 if any_failed else 0)


def cmd_run(args):
    """Run dynamic mode with RealClock."""
    # Load weights/causes if provided
    weights = None
    causes = None
    if args.weights:
        with open(args.weights) as f:
            data = json.load(f)
            weights = data.get("weights")
            causes = data.get("causes")

    # Set up clock and policy
    clock = RealClock(speed=args.speed)
    policy = RandomPolicy(seed=args.seed, weights=weights, causes=causes)

    # Set up output emitter
    emitter = JsonlEmitter(sys.stdout)

    # Create simulator
    sim = Simulator(policy=policy, clock=clock, emit=emitter)

    # Set up input queue and reader thread
    flight_queue = queue.Queue()

    def read_input():
        try:
            if args.input == "-":
                stream = sys.stdin
            else:
                stream = open(args.input)

            try:
                for flight in read_flights(stream):
                    flight_queue.put(flight)
            finally:
                if args.input != "-":
                    stream.close()
        except Exception as e:
            flight_queue.put(e)
        finally:
            flight_queue.put(None)  # Signal EOF

    reader_thread = threading.Thread(target=read_input, daemon=True)
    reader_thread.start()

    # Main loop
    running = True

    def handle_sigint(sig, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, handle_sigint)

    try:
        while running:
            # Check for input with timeout until next_due
            next_due = sim.next_due()
            timeout = 0.5 if next_due is None else max(0.001, (next_due - clock.now()) * 60 / args.speed)

            try:
                item = flight_queue.get(timeout=timeout)
                if isinstance(item, Exception):
                    raise item
                if item is None:  # EOF
                    break
                sim.submit(item)
            except queue.Empty:
                pass

            # Tick to process any due events
            sim.tick()

        # Input ended: let the flights in the air finish (skipped on Ctrl+C)
        if running:
            sim.run_until_idle()
    except KeyboardInterrupt:
        pass


def cmd_sqlite(args):
    """Fly approved flights from the shared store and write their status back."""
    from sim.sqlite_io import StoreEmitter, run_sqlite, store  # only this mode needs data/store

    weights = causes = None
    if args.weights:
        with open(args.weights) as f:
            data = json.load(f)
        weights, causes = data.get("weights"), data.get("causes")
    policy = RandomPolicy(seed=args.seed, weights=weights, causes=causes)
    if args.outcomes:
        with open(args.outcomes) as f:
            rules = json.load(f).get("outcomes", [])
        policy = ScriptedPolicy(rules, fallback=policy)  # unmatched flights: random

    db = store.connect(args.db)  # None: BHL_DB_PATH or the store default
    clock = RealClock(speed=args.speed)
    sim = Simulator(policy=policy, clock=clock, emit=StoreEmitter(db, echo=args.echo))

    running = True

    def handle_sigint(sig, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, handle_sigint)
    try:
        run_sqlite(db, sim, clock, args.poll, lambda: not running, speed=args.speed)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(prog="sim")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # scenario command
    scenario_parser = subparsers.add_parser("scenario", help="Run scenario(s)")
    scenario_parser.add_argument("paths", nargs="+", help="Scenario JSON file(s)")
    scenario_parser.set_defaults(func=cmd_scenario)

    # run command
    run_parser = subparsers.add_parser("run", help="Dynamic mode with RealClock")
    run_parser.add_argument("--in", dest="input", default="-", help="Input file (- for stdin)")
    run_parser.add_argument("--seed", type=int, default=None, help="Random seed")
    run_parser.add_argument("--speed", type=float, default=60.0, help="Sim minutes per real minute")
    run_parser.add_argument("--weights", type=str, default=None, help="JSON file with weights/causes")
    run_parser.set_defaults(func=cmd_run)

    # sqlite command
    sqlite_parser = subparsers.add_parser("sqlite", help="SQLite store mode")
    sqlite_parser.add_argument("--db", type=str, default=None, help="Store file (default: BHL_DB_PATH or data/var/bhl.db)")
    sqlite_parser.add_argument("--seed", type=int, default=None, help="Random seed")
    sqlite_parser.add_argument("--speed", type=float, default=60.0, help="Sim minutes per real minute")
    sqlite_parser.add_argument("--weights", type=str, default=None, help="JSON file with weights/causes")
    sqlite_parser.add_argument("--outcomes", type=str, default=None, help="Scenario JSON whose outcomes rules script the flights; others random")
    sqlite_parser.add_argument("--poll", type=float, default=1.0, help="Poll interval in seconds")
    sqlite_parser.add_argument("--echo", action="store_true", help="Echo events to stdout as JSONL")
    sqlite_parser.set_defaults(func=cmd_sqlite)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

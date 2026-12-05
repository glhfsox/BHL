# Drone flight simulator

Flies approved flights and reports how they ended (OVERVIEW.md §7, F1 and F3). Built as a QA environment: one engine, three modes.

| Mode | Outcomes | Clock | Use it for |
|---|---|---|---|
| `scenario` | scripted in a JSON file, deterministic | virtual: runs instantly | repeatable tests of the agent, dashboard and store |
| `run` | random at runtime; `--seed` makes a run repeatable | real time × `--speed` | live demo, soak testing (JSONL I/O) |
| `sqlite` | random or scripted; writes to store | real time × `--speed` | live demo with the store; agent and dashboard see flights fly |

Python 3, stdlib only (`sqlite` mode also imports `../store`). Run from this folder.

## Status
- Done: all three modes, random and scripted outcome policies, flight timing, overdue detection, SQLite store adapter, 5 scenarios, `check.sh` (unit tests plus all scenarios).
- Store adapter (`sim/sqlite_io.py`): polls `flights WHERE status = 'approved'`, flies them, writes `start_flight` / `report_flight` / `mark_overdue` back. Agent and dashboard just read `flights` / `events`.

## Run
```bash
bash check.sh                                   # tests + every scenario
python -m sim scenario scenarios/*.json         # events to stdout, "expect OK/FAILED" to stderr, exit 1 on failure
python -m sim run --in flights.jsonl --seed 1 --speed 600
echo '{"flight_id":"F-1","request_id":"R-1","drone_id":"D-1","distance_km":3,"speed_kmh":60,"cargo":[{"sku":"water_l","qty":2}]}' \
  | python -m sim run --in -
python -m sim sqlite --seed 1 --speed 600 --echo           # store at BHL_DB_PATH (default data/var/bhl.db); Ctrl+C stops
python -m sim sqlite --db /path/to/bhl.db --outcomes scenarios/lost_then_retry.json --echo
```
`--speed` is simulated minutes per real minute (default 60). `--weights w.json` overrides `{"weights": {...}, "causes": {...}}`. `sqlite` only: `--outcomes FILE` scripts flights with the `outcomes` rules of a scenario JSON (store ids are `F-1`, `F-2`, …), unmatched flights stay random; `--poll SECONDS` is how often the store is read (default 1, real seconds); `--echo` also prints events as JSONL; `--db PATH` overrides `BHL_DB_PATH`.

## Input: one flight per line
```json
{"flight_id": "F-1", "request_id": "R-12", "drone_id": "D-3", "distance_km": 6.1, "speed_kmh": 60,
 "cargo": [{"sku": "tourniquet", "qty": 4}], "destination": {"x_km": 4.2, "y_km": 6.1}}
```
`destination` is optional. In `sqlite` mode the store supplies all of it: `distance_km` and destination from `flights`, `speed_kmh` from `drone_types` via `fleet`, cargo from `flight_cargo.loaded`.

## Output: one event per line
| `type` | When | Fields |
|---|---|---|
| `flight_in_flight` | on submit | flight_id, request_id, drone_id, at, expected_min |
| `flight_report` | when the flight ends | flight_id, request_id, drone_id, outcome, cause, dropped, at_km, source, reported_at (OVERVIEW §5) |
| `flight_overdue` | no report after 2 × expected time | flight_id, request_id, drone_id, at, expected_min |

Timing: delivered at `distance / speed`; lost at `at_fraction` of that; returned after flying out to `at_km` and back.

## Store mapping (sqlite mode)
| Event | Store function | Effect |
|---|---|---|
| `flight_in_flight` | `store.start_flight` | flight `approved` → `in_flight`, `departed_at`, `expected_min` |
| `flight_report` | `store.report_flight` (`source: simulator`) | flight → `delivered`/`lost`/`returned`, drone `ready` or `lost`, `flight_cargo.dropped` set |
| `flight_overdue` | `store.mark_overdue` | flight `in_flight` → `overdue`, drone stays `in_flight` |

Timestamps: `expected_min` is simulated minutes; `departed_at`, `ended_at` and event `at` are stamped by the store (wall clock), so the log stays in order with the agent's writes. A write the store refuses (e.g. the operator already reported the flight) is one line on stderr; the simulator keeps going.

## Known limits
- Flights left `in_flight` when the simulator stops are not resumed; the operator reports them (`store.report_flight`, `source: operator`). Flights still `approved` are picked up on the next start.

## Outcomes
- **Random** (default weights): delivered 0.78, lost 0.12 (`fiber_break`, `shot_down`, `battery_failure`), returned 0.08 (`wind`, `low_battery`), no report 0.02 (becomes overdue).
- **Scripted**: rules are checked in order. The first match with uses left wins. A flight that matches no rule uses `fallback` (`"delivered"` or `"random"` with the scenario's `seed`).

## Scenarios
| File | Checks |
|---|---|
| `happy_path` | 3 flights, all delivered |
| `lost_then_retry` | first flight lost on a fiber break, the retry delivered |
| `two_losses_same_destination` | 2 losses to one request, the third flight delivered |
| `partial_drop` | delivered, but only part of the cargo dropped |
| `overdue` | flight never reports and becomes `flight_overdue` |

```json
{"name": "lost_then_retry", "seed": 7, "fallback": "delivered",
 "flights":  [{"at_min": 0, "flight": {"flight_id": "F-1", "...": "..."}}],
 "outcomes": [{"match": {"request_id": "R-20"}, "outcome": "lost", "cause": "fiber_break", "at_fraction": 0.7, "times": 2}],
 "expect":   [{"flight_id": "F-1", "outcome": "lost", "at_km": 4.27},
              {"type": "flight_overdue", "flight_id": "F-9"}]}
```
- `match` keys: `nth` (1-based flight number), `flight_id`, `drone_id`, `request_id`, `destination`; `{}` matches every flight.
- Rule fields: `outcome` (`delivered`, `lost`, `returned`, `no_report`), `cause`, `at_fraction`, `dropped`, `times`.
- `expect` compares only the fields it lists; floats within 0.01. `type` defaults to `flight_report`.
- To add one, drop a file into `scenarios/`. `check.sh` runs it automatically.

## Layout
`sim/`: `model.py` (Flight, Decision, Report) · `physics.py` (timing, at_km) · `clock.py` (VirtualClock, RealClock) · `policies.py` (RandomPolicy, ScriptedPolicy) · `engine.py` (Simulator) · `scenario.py` (run + expect) · `io.py` (JSONL) · `__main__.py` (CLI). Tests in `tests/`.

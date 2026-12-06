"""Stages the demo exercise for ELEOS recordings without the model (case and shots: README.md).

  python presentation/capture/director.py init          fresh store: KB, fleet, four requests already read from the radio
  python presentation/capture/director.py msg NAME      a radio message arrives in inbox; INTAKE_DELAY s later it is a request
  python presentation/capture/director.py plan NAME...  the proposals of the next agent round, in order, into dispatch.json

BHL_DB_PATH picks the store (default data/var/demo.db, never the shared bhl.db); dispatch.json is written next to it.
Intake's work (message -> request) is replayed through store.save_request exactly as intake writes it; the agent's
choice comes from dispatch.json through its DISPATCH_SCRIPT test hook. Everything else is the real code.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DB = Path(os.environ.setdefault("BHL_DB_PATH", str(REPO / "data/var/demo.db")))
if not DB.is_absolute():
    DB = REPO / DB
    os.environ["BHL_DB_PATH"] = str(DB)
DISPATCH = DB.parent / "dispatch.json"
sys.path.insert(0, str(REPO / "data/store"))
import store  # noqa: E402
from store.db import connect  # noqa: E402

INTAKE_DELAY = float(os.environ.get("INTAKE_DELAY", "4"))


def ago(minutes: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


# name: (radio text, inbox kind, minutes ago for the starting state or None for a live message, request as intake saves it)
MESSAGES = {
    "alder": ("Alder-8, grid 1.8 2.4, two wounded, need four tourniquets and six bandages, over", "clear", 14, {
        "id": "R-1", "status": "open", "sender": "Alder-8", "sender_quote": "Alder-8",
        "x_km": 1.8, "y_km": 2.4, "location_source": "message", "location_note": "grid 1.8 2.4",
        "casualties": 2, "casualties_quote": "two wounded",
        "items": [{"sku": "tourniquet", "requested": 4, "quote": "four tourniquets"},
                  {"sku": "bandage", "requested": 6, "quote": "six bandages"}]}),
    "pine": ("...Pine-1 ... at the water tower ... [static] ... three litres of water, how copy", "noisy", 11, {
        "id": "R-2", "status": "open", "sender": "Pine-1", "sender_quote": "Pine-1",
        "x_km": -2.0, "y_km": 3.5, "location_source": "landmark", "location_note": "at the water tower",
        "items": [{"sku": "water_l", "requested": 3, "quote": "three litres of water"}]}),
    "oak": ("Oak-7 here, grid 5.2 -1.0, requesting two boxes of five-five-six, over", "clear", 9, {
        "id": "R-3", "status": "open", "sender": "Oak-7", "sender_quote": "Oak-7",
        "x_km": 5.2, "y_km": -1.0, "location_source": "message", "location_note": "grid 5.2 -1.0",
        "items": [{"sku": "ammo_556_box", "requested": 2, "quote": "two boxes of five-five-six"}]}),
    "birch": ("Birch-2, need a couple of bandages and some water, over", "incomplete", 6, {
        "id": "R-4", "status": "needs_clarification", "sender": "Birch-2", "sender_quote": "Birch-2",
        "clarification": "Where are you? How much water is needed?",
        "items": [{"sku": "bandage", "requested": 2, "quote": "a couple of bandages"}],
        "unclear_items": [{"sku": "water_l", "quote": "some water", "question": "How much water is needed?"}]}),
    "willow": ("Willow-6, one km north of the tree line, three wounded, need six tourniquets, urgent, over", "clear", None, {
        "id": "R-5", "status": "open", "sender": "Willow-6", "sender_quote": "Willow-6",
        "x_km": 4.2, "y_km": 7.1, "location_source": "landmark", "location_note": "1 km north of the tree line",
        "casualties": 3, "casualties_quote": "three wounded",
        "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}]}),
    "maple": ("This is Maple-5, grid -3.0 -2.5, four litres of water when you can, over", "clear", None, {
        "id": "R-6", "status": "open", "sender": "Maple-5", "sender_quote": "Maple-5",
        "x_km": -3.0, "y_km": -2.5, "location_source": "message", "location_note": "grid -3.0 -2.5",
        "items": [{"sku": "water_l", "requested": 4, "quote": "four litres of water"}]}),
}

# What the model would have proposed. Every one passes all seven checks on the demo fleet.
PLANS = {
    # round 1: the model starts with Pine-1's water (the operator rejects it), then Willow-6's tourniquets
    "pine": {"request_id": "R-2", "drone_id": "D-1", "spool_type_id": "spool-5km", "items": {"water_l": 2}},
    "willow": {"request_id": "R-5", "drone_id": "D-1", "spool_type_id": "spool-10km", "items": {"tourniquet": 6}},
    # round 2: everything for Alder-8 (the operator edits drone and load before approving)
    "alder": {"request_id": "R-1", "drone_id": "D-2", "spool_type_id": "spool-5km", "items": {"tourniquet": 4, "bandage": 6}},
    # round 3: Birch-2, once the operator has given its place and the water quantity
    "birch": {"request_id": "R-4", "drone_id": "D-4", "spool_type_id": "spool-5km", "items": {"bandage": 2, "water_l": 2}},
}


def arrive(conn, name: str, at: str | None, delay: float) -> None:
    text, kind, _, request = MESSAGES[name]
    received = at or ago(0)
    inbox_id = conn.execute("INSERT INTO inbox (text, kind, received_at) VALUES (?, ?, ?)",
                            (text, kind, received)).lastrowid
    conn.commit()
    if delay:
        time.sleep(delay)  # the time intake would take
    store.save_request(conn, {**request, "received_at": received}, inbox_id)


def init() -> None:
    if DB.name == "bhl.db":
        sys.exit("refusing to reset the shared store: set BHL_DB_PATH to a demo file")
    DB.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(DB) + suffix).unlink(missing_ok=True)  # fails while ELEOS or the simulator has it open: stop them first
    subprocess.run([sys.executable, str(REPO / "data/kb/load_kb.py")], check=True)
    subprocess.run([sys.executable, "-m", "store", "init", "--seed", "seed/demo.json"], cwd=REPO / "data/store", check=True)
    conn = connect()
    for name, (_, _, minutes, _) in MESSAGES.items():
        if minutes is not None:
            arrive(conn, name, ago(minutes), 0)
    print("demo store ready:", DB)


def main(argv: list[str]) -> int:
    if argv[:1] == ["init"]:
        init()
    elif argv[:1] == ["msg"] and len(argv) == 2 and argv[1] in MESSAGES:
        arrive(connect(), argv[1], None, INTAKE_DELAY)
    elif argv[:1] == ["plan"] and len(argv) > 1 and all(n in PLANS for n in argv[1:]):
        DISPATCH.write_text(json.dumps([PLANS[n] for n in argv[1:]]))
        print("next round:", ", ".join(PLANS[n]["request_id"] for n in argv[1:]), "->", DISPATCH)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""A real store (data/store) in a temp file for the tests, with the knowledge-base stub of kb_stub.sql."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import store

NOW = datetime.now(UTC)
TREE_LINE, TOWER = (4.2, 6.1), (-2.0, 3.5)


def ago(minutes: float) -> str:
    return (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_db(path):
    db = store.connect(path)
    db.executescript(Path(__file__).with_name("kb_stub.sql").read_text())
    store.init_db(db)
    fleet = [{"drone_id": d, "type_id": "fpv-fiber-10"} for d in ("D-1", "D-2", "D-3")]
    store.seed(db, {"fleet": fleet, "spools": {"spool-10km": 5}, "stock": {"tourniquet": 40, "water_l": 10}})
    return db


def request(db, rid: str, place=TREE_LINE, minutes: float = 0, casualties: int = 0, status: str = "open", **items: int):
    x, y = place or (None, None)
    rows = [{"sku": sku, "requested": qty, "quote": "q"} for sku, qty in items.items()]
    store.save_request(
        db,
        {"id": rid, "status": status, "sender": "Birch-2", "x_km": x, "y_km": y, "casualties": casualties,
         "received_at": ago(minutes), "items": rows},
    )  # fmt: skip


def proposal(request_id: str = "R-1", drone: str = "D-1", spool: str = "spool-10km", **items: int) -> dict:
    return {"request_id": request_id, "drone_id": drone, "spool_type_id": spool, "items": items}

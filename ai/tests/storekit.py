"""A real store (data/store) in a temp file for the tests, with the knowledge base of data/kb through its loader."""

from datetime import UTC, datetime, timedelta

import load_kb
import store

NOW = datetime.now(UTC)
TREE_LINE, TOWER = (4.2, 6.1), (-2.0, 3.5)


def ago(minutes: float) -> str:
    return (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_db(path):
    load_kb.load(path)  # the KB tables come first: the store's tables point to them
    db = store.connect(path)
    store.init_db(db)
    fleet = [{"drone_id": d, "type_id": "fpv-fiber-10"} for d in ("D-1", "D-2", "D-3")]
    store.seed(db, {"fleet": fleet, "spools": {"spool-10km": 5}, "stock": {"tourniquet": 40, "water_l": 10}})
    return db


def request(db, rid: str, place=TREE_LINE, minutes: float = 0, casualties: int = 0, status: str = "open",
            unclear: tuple = (), **items: int):  # fmt: skip
    """unclear: skus named without a quantity ("some water_l")."""
    x, y = place or (None, None)
    rows = [{"sku": sku, "requested": qty, "quote": "q"} for sku, qty in items.items()]
    vague = [{"sku": sku, "quote": f"some {sku}", "question": f"How many {sku}?"} for sku in unclear]
    store.save_request(
        db,
        {"id": rid, "status": status, "sender": "Birch-2", "x_km": x, "y_km": y, "casualties": casualties,
         "received_at": ago(minutes), "items": rows, "unclear_items": vague},
    )  # fmt: skip


def proposal(request_id: str = "R-1", drone: str = "D-1", spool: str = "spool-10km", **items: int) -> dict:
    return {"request_id": request_id, "drone_id": drone, "spool_type_id": spool, "items": items}

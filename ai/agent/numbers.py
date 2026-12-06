"""Every number on the proposal card: the urgency score and the flight checks. Plain code, no model, no I/O.

Rows are dicts or sqlite3.Row shaped as contracts/data/knowledge-base.md defines them, so each result cites its kb_ref.
A failed check is reported, never raised: the operator is the only gate.
"""

from math import hypot


class KBError(Exception):
    """The knowledge base states a rule this code does not know. Never the model's fault."""


class Unusable(ValueError):
    """A proposal that cannot be checked: an unknown id, a load that is not {sku: whole number above zero}, …
    The model's mistake, told back to it. Any other error is a bug or a knowledge-base problem."""

    request_id: str | None = None  # the request the model was working on, when known: the operator can /hold it


class ModelDown(Exception):
    """The model could not be asked: Ollama not running, an HTTP error, too slow, or the snapshot did not fit."""


def rule(params: dict, key: str, known: str) -> None:
    # The KB names the rule and this code knows one: fail instead of computing by a rule the KB no longer states.
    if params[key]["value_text"] != known:
        raise KBError(f"kb_params.{key} is {params[key]['value_text']!r}; this code only knows {known!r}")


def score(levels: list, casualties: int, waiting_min: float, params: dict) -> dict:
    """levels: the urgency_levels rows of the request's items. params: kb_params rows by key."""
    rule(params, "request_level", "highest_item")
    rule(params, "score_combine", "sum")
    top = max(levels, key=lambda level: level["points"])
    terms = [{"term": top["id"], "points": top["points"], "kb_ref": top["kb_ref"]}]
    for term, amount, rate, cap in (
        ("casualties", casualties, "casualty_points", "casualty_cap"),
        ("waiting_min", waiting_min, "waiting_points_per_min", "waiting_cap"),
    ):
        points = min(amount * params[rate]["value_num"], params[cap]["value_num"])
        terms.append({"term": term, "amount": amount, "points": points, "kb_ref": params[rate]["kb_ref"]})
    return {"total": sum(t["points"] for t in terms), "terms": terms}


def distance(x_km: float, y_km: float, params: dict) -> float:
    """From the post, rounded to metres like the store does (contracts/data/store.md)."""
    rule(params, "distance", "straight_line")
    return round(hypot(x_km - params["post_x_km"]["value_num"], y_km - params["post_y_km"]["value_num"]), 3)


def cargo_kg(load: dict, items: dict) -> float:
    """Weight of {sku: qty}; items: rows by sku. Rounded to grams so that 3 × 0.1 kg fits a 0.3 kg limit."""
    return round(sum(qty * items[sku]["unit_weight_kg"] for sku, qty in load.items()), 3)


def fit_load(items: list, room_kg: float, stock: dict) -> dict:
    """The load {sku: qty} that fits room_kg: the level with the most points first, then the next with what is left.

    items: rows with sku, points, unit_weight_kg, still_needed; stock: on hand by sku. Items of one level take one
    unit each in turn, the lighter first, so none of them is left out. Counted in grams, like cargo_kg.
    """
    room, load = round(room_kg * 1000), {}
    for points in sorted({i["points"] for i in items}, reverse=True):
        level = sorted((i for i in items if i["points"] == points), key=lambda i: (i["unit_weight_kg"], i["sku"]))
        added = True
        while added:
            added = False
            for i in level:
                sku, grams = i["sku"], round(i["unit_weight_kg"] * 1000)
                if load.get(sku, 0) < min(i["still_needed"], stock.get(sku, 0)) and grams <= room:
                    load[sku], room, added = load.get(sku, 0) + 1, room - grams, True
    return load


def fiber_km(distance_km: float, spool_type) -> float:
    """Fiber a flight unwinds from this spool type."""
    # shortcut: fiber is counted one way, also on a round trip; change here if the KB says the way back needs it
    return round(distance_km * spool_type["slack_factor"], 3)


def flight_checks(
    x_km: float,
    y_km: float,
    load: dict,  # {sku: qty}, as in the proposal
    drone_type,  # drone_types row
    spool_type,  # spool_types row
    items: dict,  # items rows by sku
    stock: dict,  # on hand by sku
    spools_on_hand: int,  # of this spool type
    params: dict,  # kb_params rows by key
) -> dict:
    """Weight, battery, fiber and stock for one flight. An unknown sku is a KeyError: the caller checks the skus first."""
    if not load or any(type(qty) is not int or qty < 1 for qty in load.values()):
        raise Unusable(f"quantities must be positive whole numbers: {load}")
    km = distance(x_km, y_km, params)
    cargo = cargo_kg(load, items)

    def limit(check: str, used: float, most: float, unit: str, row) -> dict:
        used, most = round(used, 3), round(most, 3)
        return {"check": check, "used": used, "limit": most, "unit": unit, "ok": used <= most, "kb_ref": row["kb_ref"]}

    short = {sku: stock.get(sku, 0) for sku, qty in load.items() if qty > stock.get(sku, 0)}
    if spools_on_hand < 1:
        short[spool_type["type_id"]] = spools_on_hand
    legs = 2 if drone_type["round_trip"] else 1
    return {
        "distance_km": km,
        "cargo_kg": cargo,
        "checks": [
            limit("weight", cargo + spool_type["weight_kg"], drone_type["payload_kg"], "kg", drone_type),
            limit(
                "battery",
                km * legs,
                drone_type["range_km"] * (1 - drone_type["battery_reserve"]),
                "km",
                drone_type,
            ),
            limit("fiber", fiber_km(km, spool_type), spool_type["length_km"], "km", spool_type),
            {"check": "stock", "ok": not short, "short": short},  # short: what is on hand of each thing that is missing
        ],
    }

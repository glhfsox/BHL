"""The proposal card the operator reads before deciding. Pure text from numbers computed elsewhere."""


def failed(result: dict) -> list[str]:
    return [c["check"] for c in result["checks"] if not c["ok"]]


def plain(text) -> str:
    """Text that came from a field message, safe inside the card's code block and in the dialog title."""
    return " ".join(str(text).split()).replace("`", "'")


def check_line(c: dict) -> str:
    verdict = "OK" if c["ok"] else "FAILED"
    if "limit" in c:  # weight, battery, fiber
        return f"{c['check']} {c['used']:g} of {c['limit']:g} {c['unit']} {verdict}"
    if c["ok"]:
        return f"{c['check']} OK"
    detail = {
        "stock": lambda: "on hand: " + ", ".join(f"{n} {what}" for what, n in c["short"].items()),
        "need": lambda: "still needed: " + ", ".join(f"{n} {sku}" for sku, n in c["over"].items()),
        "drone": lambda: c["status"],
        "request": lambda: "held" if c["held"] else c["state"],
    }[c["check"]]()
    return f"{c['check']} FAILED ({detail})"


def card(request: dict, proposal: dict, result: dict, on_hand: dict, attempt: str, place: str) -> str:
    """request: a state.request() row. result: state.check(). on_hand: {sku: amount} before this flight.

    attempt and place are short texts for the header ("1 of 3", "2 of 5" or "not in the queue").
    """
    load = proposal["items"]
    left = {i["sku"]: i["still_needed"] - load.get(i["sku"], 0) for i in request["items"] if i["still_needed"]}
    left = ", ".join(f"{n} {sku}" for sku, n in left.items() if n > 0)
    sender = plain(request["sender"] or "unknown sender")
    send = ", ".join(f"{qty} {sku}" for sku, qty in load.items())
    if not any(i["still_needed"] for i in request["items"]):
        send += "   (nothing of this request is still needed)"
    else:
        send += f"   (partial, left for later: {left})" if left else "   (all that is still needed)"
    lines = [
        f"NEXT DELIVERY   request {request['request_id']} → {sender}        attempt {attempt} · queue place {place}",
        f"Send:      {send}",
        f"With:      {proposal['drone_id']} · {proposal['spool_type_id']} · {result['distance_km']:g} km"
        + f" · cargo {result['cargo_kg']:g} kg",
    ]
    if score := request["score"]:
        level, wounded, waiting = score["terms"]
        refs = ", ".join(dict.fromkeys(term["kb_ref"] for term in score["terms"]))
        lines.append(
            f"Why:       {level['term']} +{level['points']:g} · {wounded['amount']} wounded +{wounded['points']:g}"
            f" · waiting {waiting['amount']} min +{waiting['points']:g} = {score['total']:g}   [{refs}]"
        )
    else:
        lines.append("Why:       nothing of this request is still needed")
    first, *rest = [check_line(c) for c in result["checks"]]
    lines += ["Checks:    " + first, *("           " + line for line in rest)]
    if request["lost_flights"]:
        limit = " (loss limit reached)" if request["loss_limit_reached"] else ""
        lines.append(f"Warning:   {request['lost_flights']} flights lost to this place{limit}")
    stock = ", ".join(f"{sku} {on_hand.get(sku, 0)} → {on_hand.get(sku, 0) - qty}" for sku, qty in load.items())
    inbox = ", ".join(map(str, request["inbox"])) or "none linked"
    lines.append(f"Sources:   inbox {inbox} · stock: {stock}")
    return "```\n" + "\n".join(lines) + "\n```"

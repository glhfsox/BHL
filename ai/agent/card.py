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


def lost(flight: dict) -> str:
    """F-3 (fiber_break, at 6.1 km): flight_id, cause and at_km of a lost flight."""
    where = "" if flight["at_km"] is None else f", at {flight['at_km']:g} km"
    return f"{flight['flight_id']} ({plain(flight['cause'] or 'cause unknown')}{where})"  # cause: the operator's words too


def amounts(load: dict) -> str:
    return ", ".join(f"{qty} {sku}" for sku, qty in load.items() if qty) or "nothing"


def flight_card(kind: str, report: dict, flight: dict, cargo: dict, request: dict, drone_status: str, held: str | None) -> str:
    """The end of a flight as the operator reads it at their next command.

    kind: flight_report or flight_overdue. report: the event's payload. flight: the flights row. cargo: {sku: loaded}.
    request: a state.request() row after the report. held: the note when the agent has just held it (loss limit).
    """
    fid, rid = flight["flight_id"], request["request_id"]
    left = amounts({i["sku"]: i["still_needed"] for i in request["items"]})
    head = f"{fid} → {plain(request['sender'] or rid)} · request {rid} · {flight['drone_id']} · {flight['spool_type_id']}"
    if kind == "flight_overdue":
        lines = [
            f"FLIGHT OVERDUE   {head}",
            f"Expected: {report.get('expected_min') or '?'} min, no report since",
            f"Confirm:  /outcome {fid} delivered|lost|returned [cause]",
        ]
        return "```\n" + "\n".join(lines) + "\n```"
    outcome, dropped = report["outcome"], {d["sku"]: d["qty"] for d in report.get("dropped") or []}
    lines = [f"FLIGHT {outcome.upper()}   {head} · reported by {report.get('source') or '?'}"]
    if outcome == "lost":
        lines.append(f"Lost:      {lost(flight)}: {amounts(cargo)}, the spool and drone {flight['drone_id']}")
    elif outcome == "returned":
        why = f" ({plain(report['cause'])})" if report.get("cause") else ""
        lines.append(f"Returned:  {amounts(cargo)} back in stock{why}")
    else:
        lines.append(f"Dropped:   {amounts(dropped)} of {amounts(cargo)}")
    state = "on hold" if request["held"] else request["state"]
    lines.append(f"Now:       request {rid} {state}, still needed: {left} · drone {flight['drone_id']} {drone_status}")
    if held:
        lines.append(f"Next:      {held}")
    elif any(i["still_needed"] for i in request["items"]) and not request["held"]:
        then = "proposes a retry and shows what changed" if outcome == "lost" else "plans a new flight"
        lines.append(f"Next:      back in the queue: /next {then}")
    return "```\n" + "\n".join(lines) + "\n```"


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
    part = " (clear part)" if request["state"] == "needs_clarification" else ""  # approval splits it (#40)
    lines = [
        f"NEXT DELIVERY   request {request['request_id']}{part} → {sender}        attempt {attempt} · queue place {place}",
        f"Send:      {send}",
        *(
            f'Unclear:   {u["sku"]} "{plain(u["quote"])}" — ask the sender: {plain(u["question"])}'
            "   [kb/triage.md#unclear-items]"
            for u in request["unclear"]
        ),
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
        loss = request["last_loss"]  # set whenever lost_flights is: the same flights
        lines.append(f"Warning:   {request['lost_flights']} flights lost to this place{limit}")
        lines.append(f"Changed:   vs {lost(loss)}")
        for what, was, now in (
            ("drone", loss["drone_id"], proposal["drone_id"]),
            ("spool", loss["spool_type_id"], proposal["spool_type_id"]),
            ("load", amounts(loss["items"]), amounts(dict(sorted(load.items())))),  # both by sku: same load, same text
        ):
            lines.append(f"           {what} same ({now})" if was == now else f"           {what} {was} → {now}")
    stock = ", ".join(f"{sku} {on_hand.get(sku, 0)} → {on_hand.get(sku, 0) - qty}" for sku, qty in load.items())
    inbox = ", ".join(map(str, request["inbox"])) or "none linked"
    lines.append(f"Sources:   inbox {inbox} · stock: {stock}")
    return "```\n" + "\n".join(lines) + "\n```"

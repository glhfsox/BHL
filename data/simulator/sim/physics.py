def one_way_minutes(flight) -> float:
    """Calculate one-way flight time in minutes."""
    return flight.distance_km / flight.speed_kmh * 60


def report_minutes(flight, decision) -> float:
    """Calculate when the report will be received."""
    one_way = one_way_minutes(flight)
    if decision.outcome == "delivered":
        return one_way
    elif decision.outcome == "lost":
        return decision.at_fraction * one_way
    elif decision.outcome == "returned":
        return 2 * decision.at_fraction * one_way
    else:
        # For NO_REPORT, this shouldn't be called, but handle it
        return float('inf')


def at_km(flight, decision) -> float:
    """Calculate the location where the event happened."""
    if decision.outcome == "delivered":
        return flight.distance_km
    else:
        return round(decision.at_fraction * flight.distance_km, 2)

from dataclasses import dataclass

OUTCOMES = ("delivered", "lost", "returned")
NO_REPORT = "no_report"


@dataclass(frozen=True)
class Flight:
    flight_id: str
    request_id: str
    drone_id: str
    distance_km: float
    speed_kmh: float
    cargo: tuple
    destination: dict | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "Flight":
        required = ["flight_id", "request_id", "drone_id", "distance_km", "speed_kmh", "cargo"]
        for key in required:
            if key not in d:
                raise ValueError(f"Missing required key: {key}")

        distance_km = d["distance_km"]
        speed_kmh = d["speed_kmh"]
        if distance_km <= 0:
            raise ValueError(f"distance_km must be positive, got {distance_km}")
        if speed_kmh <= 0:
            raise ValueError(f"speed_kmh must be positive, got {speed_kmh}")

        cargo_list = d.get("cargo", [])
        cargo_tuple = tuple(cargo_list) if isinstance(cargo_list, list) else cargo_list

        return cls(
            flight_id=d["flight_id"],
            request_id=d["request_id"],
            drone_id=d["drone_id"],
            distance_km=distance_km,
            speed_kmh=speed_kmh,
            cargo=cargo_tuple,
            destination=d.get("destination", None)
        )

    def to_dict(self) -> dict:
        return {
            "flight_id": self.flight_id,
            "request_id": self.request_id,
            "drone_id": self.drone_id,
            "distance_km": self.distance_km,
            "speed_kmh": self.speed_kmh,
            "cargo": list(self.cargo),
            "destination": self.destination,
        }


@dataclass(frozen=True)
class Decision:
    outcome: str
    cause: str | None = None
    at_fraction: float = 1.0
    dropped: tuple | None = None

    @property
    def reports(self) -> bool:
        return self.outcome != NO_REPORT


@dataclass(frozen=True)
class Report:
    flight_id: str
    request_id: str
    drone_id: str
    outcome: str
    cause: str | None
    dropped: tuple
    at_km: float
    reported_at: str
    source: str = "simulator"

    def to_dict(self) -> dict:
        return {
            "flight_id": self.flight_id,
            "request_id": self.request_id,
            "drone_id": self.drone_id,
            "outcome": self.outcome,
            "cause": self.cause,
            "dropped": list(self.dropped),
            "at_km": self.at_km,
            "source": self.source,
            "reported_at": self.reported_at,
        }

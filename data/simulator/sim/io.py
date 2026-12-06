import json
from sim.model import Flight


def read_flights(stream):
    """Read flights from JSONL stream.

    Args:
        stream: file-like object (stdin, file, etc.)

    Yields:
        Flight objects
    """
    for line in stream:
        line = line.strip()
        if not line:
            continue
        flight_dict = json.loads(line)
        yield Flight.from_dict(flight_dict)


class JsonlEmitter:
    """Emit events as JSONL to a stream."""

    def __init__(self, stream):
        self.stream = stream

    def __call__(self, event: dict) -> None:
        """Emit an event as a JSON line."""
        json.dump(event, self.stream)
        self.stream.write("\n")
        self.stream.flush()

import time
from datetime import datetime, timezone, timedelta

DEFAULT_START = datetime(2026, 12, 5, 16, 0, 0, tzinfo=timezone.utc)


class VirtualClock:
    def __init__(self, start: datetime = DEFAULT_START):
        self.start = start
        self._now = 0.0

    def now(self) -> float:
        """Return minutes since clock start."""
        return self._now

    def sleep_until(self, t: float) -> None:
        """Advance clock to t (instantly, no real sleep)."""
        self._now = max(self._now, t)

    def iso(self, t: float) -> str:
        """Convert minutes to ISO-8601 UTC string."""
        dt = self.start + timedelta(minutes=t)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class RealClock:
    def __init__(self, speed: float = 60.0, start: datetime | None = None):
        self.speed = speed
        self.start = start if start is not None else datetime.now(tz=timezone.utc)
        self.t0 = time.monotonic()

    def now(self) -> float:
        """Return minutes since clock start, accounting for speed."""
        elapsed = time.monotonic() - self.t0
        return elapsed * self.speed / 60

    def sleep_until(self, t: float) -> None:
        """Sleep until simulated time t."""
        current = self.now()
        if t > current:
            real_seconds = (t - current) * 60 / self.speed
            time.sleep(max(0, real_seconds))

    def iso(self, t: float) -> str:
        """Convert minutes to ISO-8601 UTC string."""
        dt = self.start + timedelta(minutes=t)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

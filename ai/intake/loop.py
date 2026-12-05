"""The poll loop. Each tick will process pending inbox rows (later tasks); for now a tick does nothing."""

import logging
import threading
from collections.abc import Callable

log = logging.getLogger("intake")


def tick() -> None:
    """One poll: read pending inbox rows and process them. Empty until the store is wired in."""


def run(stop: threading.Event, poll_seconds: float, on_tick: Callable[[], None] = tick) -> None:
    """Call on_tick every poll_seconds until stop is set. A tick error is logged; the loop goes on."""
    log.info("intake started, poll every %ss", poll_seconds)
    while not stop.is_set():
        try:
            on_tick()
        except Exception:
            log.exception("tick failed")
        stop.wait(poll_seconds)
    log.info("intake stopped")

"""Start intake: `uv run python -m intake` from ai/. Stops cleanly on Ctrl-C or SIGTERM."""

import logging
import signal
import sys
import threading

from intake import config, loop


def main() -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    loop.run(stop, config.load().poll_seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())

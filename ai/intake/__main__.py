"""Start intake: `./run-intake.sh` in ai/ (puts data/store on PYTHONPATH). Stops cleanly on Ctrl-C or SIGTERM.

The shared file is `BHL_DB_PATH`; run the KB loader and `store init` first (contracts/data/store.md).
"""

import logging
import signal
import sys
import threading

from intake import config, loop, storage


def main() -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    settings, db, state = config.load(), storage.connect(), loop.State()
    try:
        loop.run(stop, settings.poll_seconds, lambda: loop.tick(
            db, max_tries=settings.max_tries, state=state, last_place_min=settings.last_place_min,
            merge_window_min=settings.merge_window_min, max_wait_s=settings.max_wait_s,
            call_timeout_s=settings.call_timeout_s), wait=lambda: state.wait(settings.poll_seconds))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

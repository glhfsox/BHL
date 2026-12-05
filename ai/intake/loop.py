"""The poll loop. Each tick processes the pending inbox rows, oldest first."""

import logging
import sqlite3
import threading
from collections.abc import Callable

import store

from intake import location, storage
from intake.extract import Chat, ollama_chat
from intake.process import process
from intake.validate import Failed

log = logging.getLogger("intake")


WAIT = (ConnectionError, sqlite3.OperationalError)  # Ollama unreachable, the file locked: wait, never give up


def tick(db: sqlite3.Connection, chat: Chat = ollama_chat, max_tries: int = 5, strikes: dict[int, int] | None = None,
         last_place_min: float = 10.0, merge_window_min: float = 10.0) -> int:
    """Process pending rows in id order; return how many were finished (`done` or `failed`).

    A message the model cannot get right, or the store refuses, becomes `failed`. Any other error leaves the row
    `pending` with attempts + 1 and the error noted, and ends the tick, so the order is kept and the row is tried again
    on the next tick. Ollama unreachable or a locked file (`WAIT`) never fails a row. Other errors (a bug, an Ollama
    HTTP error) are counted in `strikes` (inbox id → count, kept by the caller between ticks); at `max_tries` the row
    becomes `failed`, so one bad message cannot stop the queue.
    A message without a place takes the sender's place from a request at most `last_place_min` minutes older.
    A repeat from the same sender updates their request (`storage.find_target`, window `merge_window_min`).
    """
    strikes = {} if strikes is None else strikes
    rows = storage.pending(db)
    if not rows:
        return 0
    aliases, landmarks, post = storage.load_aliases(db), storage.load_landmarks(db), storage.post_place(db)
    catalog = storage.load_catalog(db)
    finished = 0
    for row in rows:
        try:
            result = process(row["text"], aliases, chat, catalog=catalog)
            if isinstance(result, Failed):
                storage.mark_failed(db, row["id"], "; ".join(result.errors))
                log.warning("inbox %s failed: %s", row["id"], result.errors)
            else:
                last = storage.last_place(db, result.request["sender"], row["received_at"], last_place_min)
                request = location.locate(result.request, result.extraction, landmarks, last, post)
                try:
                    stated = location.resolve(result.extraction, landmarks, None, post) != location.WHERE
                    rid, kind = storage.save(db, row, request, result.modes, stated, merge_window_min)
                    log.info("inbox %s -> %s %s", row["id"], rid, kind)
                except (store.Refused, sqlite3.IntegrityError) as err:
                    storage.mark_failed(db, row["id"], f"store refused the request: {err}")
                    log.warning("inbox %s failed: store refused: %s", row["id"], err)
        except Exception as err:  # noqa: BLE001 — any other error must keep the row, never drop it
            error = f"{type(err).__name__}: {err}"
            if not isinstance(err, WAIT):
                strikes[row["id"]] = strikes.get(row["id"], 0) + 1
            give_up = strikes.get(row["id"], 0) >= max_tries
            log.warning("inbox %s %s: %s", row["id"], "failed" if give_up else "stays pending", error)
            try:
                (storage.mark_failed if give_up else storage.note_retry)(db, row["id"], error)
            except sqlite3.Error:
                log.exception("could not note the error on inbox %s", row["id"])
            if not give_up:
                return finished
            strikes.pop(row["id"], None)
            finished += 1
            continue
        finished += 1
    return finished


def run(stop: threading.Event, poll_seconds: float, on_tick: Callable[[], object]) -> None:
    """Call on_tick every poll_seconds until stop is set. A tick error is logged; the loop goes on."""
    log.info("intake started, poll every %ss", poll_seconds)
    while not stop.is_set():
        try:
            on_tick()
        except Exception:
            log.exception("tick failed")
        stop.wait(poll_seconds)
    log.info("intake stopped")

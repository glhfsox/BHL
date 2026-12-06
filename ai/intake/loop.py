"""The poll loop. Each tick processes the pending inbox rows, oldest first.

Time limits (T8; revisit when the whole system runs in simulation, see STATE.md):
- one model call stops after `INTAKE_CALL_TIMEOUT_S` (intake/extract.py);
- one message gets `INTAKE_MAX_WAIT_S` of model work, counted over its own tries only (waiting in the queue does not
  count); a retry starts only if a whole call still fits; when the time is used up the row becomes `failed`;
- Ollama down (connection refused) for `INTAKE_MAX_WAIT_S`: the next refused try fails every pending row, for manual
  entry;
- while Ollama is down the wait between ticks doubles from the poll interval up to `BACKOFF_MAX_S`.
"""

import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import store

from intake import location, storage
from intake.extract import Chat, ollama_chat
from intake.process import process
from intake.validate import Failed

log = logging.getLogger("intake")

DOWN = ConnectionError  # Ollama refuses the connection: every row would fail the same way, so wait in order
BUSY = sqlite3.OperationalError  # the file is locked by another process: wait in order, no strike
BACKOFF_MAX_S = 10.0
SLACK_S = 1.0  # a timed-out call is measured a bit over the timeout; two 45 s calls must still fit in 90 s


@dataclass
class State:
    """What the loop remembers between ticks. In memory only: a restart gives every message a fresh budget."""

    strikes: dict[int, int] = field(default_factory=dict)  # inbox id → failed tries (not DOWN or BUSY)
    spent: dict[int, float] = field(default_factory=dict)  # inbox id → seconds of model work so far
    down_since: float | None = None  # when Ollama first refused, on the loop's clock
    down_ticks: int = 0  # ticks in a row that ended with Ollama down

    def wait(self, poll_seconds: float) -> float:
        """Seconds until the next tick: the poll interval, doubled per tick with Ollama down, at most BACKOFF_MAX_S."""
        if not self.down_ticks:
            return poll_seconds
        return min(poll_seconds * 2 ** (self.down_ticks - 1), max(BACKOFF_MAX_S, poll_seconds))

    def forget(self, inbox_id: int) -> None:
        self.strikes.pop(inbox_id, None)
        self.spent.pop(inbox_id, None)


def tick(db: sqlite3.Connection, chat: Chat = ollama_chat, max_tries: int = 5, state: State | None = None,
         last_place_min: float = 10.0, merge_window_min: float = 10.0, max_wait_s: float = 90.0,
         call_timeout_s: float = 45.0, clock: Callable[[], float] = time.monotonic) -> int:
    """Process pending rows; return how many were finished (`done` or `failed`).

    Order: by id, but a row with a failed try goes after the rows not tried yet, so one bad message does not hold up
    the queue. A message the model cannot get right, or the store refuses, becomes `failed`. Ollama down (DOWN) or a
    locked file (BUSY) leaves the row `pending` (attempts + 1, error noted) and ends the tick, so the order is kept.
    Any other error (a timeout, an Ollama HTTP error, a bug) is a strike: the row stays `pending` and the tick goes
    on; at `max_tries` strikes, or when the message's `max_wait_s` of model work is used up, it becomes `failed`.
    `state` is kept by the caller between ticks.
    A message without a place takes the sender's place from a request at most `last_place_min` minutes older.
    A repeat from the same sender updates their request (`storage.find_target`, window `merge_window_min`).
    """
    state = State() if state is None else state
    rows = storage.pending(db)
    ids = {row["id"] for row in rows}
    for gone in (set(state.strikes) | set(state.spent)) - ids:  # finished elsewhere (e.g. by the operator)
        state.forget(gone)
    if not rows:
        state.down_since, state.down_ticks = None, 0
        return 0
    rows = sorted(rows, key=lambda row: row["id"] in state.spent)  # stable: id order inside each group
    aliases, landmarks, post = storage.load_aliases(db), storage.load_landmarks(db), storage.post_place(db)
    catalog = storage.load_catalog(db)
    finished = 0
    for row in rows:
        rid = row["id"]
        spent = state.spent.get(rid, 0.0)
        if spent + call_timeout_s > max_wait_s + SLACK_S:
            _give_up(db, rid, state, f"no result within {max_wait_s:g} s of model work")
            finished += 1
            continue
        started = clock()
        try:
            result = process(row["text"], aliases, chat, catalog=catalog,
                             deadline=started + max_wait_s + SLACK_S - spent, call_s=call_timeout_s, clock=clock)
            state.down_since, state.down_ticks = None, 0
            if isinstance(result, Failed):
                storage.mark_failed(db, rid, "; ".join(result.errors))
                log.warning("inbox %s failed: %s", rid, result.errors)
            else:
                last = None if result.unread_place else storage.last_place(
                    db, result.request["sender"], row["received_at"], last_place_min)
                request = location.locate(result.request, result.extraction, landmarks, last, post)
                try:
                    stated = result.unread_place or (
                        location.resolve(result.extraction, landmarks, None, post) != location.WHERE)
                    saved, kind = storage.save(db, row, request, result.modes, stated, merge_window_min)
                    log.info("inbox %s -> %s %s", rid, saved, kind)
                except (store.Refused, sqlite3.IntegrityError) as err:
                    storage.mark_failed(db, rid, f"store refused the request: {err}")
                    log.warning("inbox %s failed: store refused: %s", rid, err)
        except Exception as err:  # noqa: BLE001 — any other error must keep the row, never drop it
            error = f"{type(err).__name__}: {err}"
            if isinstance(err, DOWN | BUSY):
                if isinstance(err, DOWN):
                    state.down_since = clock() if state.down_since is None else state.down_since
                    state.down_ticks += 1
                    if clock() - state.down_since >= max_wait_s:
                        return finished + _fail_all(db, rows, state, f"Ollama unavailable for {max_wait_s:g} s: {error}")
                log.warning("inbox %s stays pending: %s", rid, error)
                _note(db, rid, error, failed=False)
                return finished
            state.down_since, state.down_ticks = None, 0  # Ollama answered, even if badly
            state.strikes[rid] = state.strikes.get(rid, 0) + 1
            state.spent[rid] = spent + clock() - started
            if state.strikes[rid] >= max_tries or state.spent[rid] + call_timeout_s > max_wait_s + SLACK_S:
                _give_up(db, rid, state, error)
                finished += 1
            else:
                log.warning("inbox %s stays pending: %s", rid, error)
                _note(db, rid, error, failed=False)
            continue
        state.forget(rid)
        finished += 1
    return finished


def _give_up(db: sqlite3.Connection, inbox_id: int, state: State, error: str) -> None:
    log.warning("inbox %s failed: %s", inbox_id, error)
    _note(db, inbox_id, error, failed=True)
    state.forget(inbox_id)


def _fail_all(db: sqlite3.Connection, rows: list[sqlite3.Row], state: State, error: str) -> int:
    """Ollama has been down too long: every row still pending goes to manual entry. The down clock keeps running."""
    still = {row["id"] for row in storage.pending(db)}
    rows = [row for row in rows if row["id"] in still]
    for row in rows:
        _give_up(db, row["id"], state, error)
    return len(rows)


def _note(db: sqlite3.Connection, inbox_id: int, error: str, failed: bool) -> None:
    try:
        (storage.mark_failed if failed else storage.note_retry)(db, inbox_id, error)
    except sqlite3.Error:
        log.exception("could not note the error on inbox %s", inbox_id)


def run(stop: threading.Event, poll_seconds: float, on_tick: Callable[[], object],
        wait: Callable[[], float] | None = None) -> None:
    """Call on_tick until stop is set, waiting `wait()` seconds between ticks (default poll_seconds).

    A tick error is logged; the loop goes on.
    """
    log.info("intake started, poll every %ss", poll_seconds)
    while not stop.is_set():
        try:
            on_tick()
        except Exception:
            log.exception("tick failed")
        stop.wait(wait() if wait else poll_seconds)
    log.info("intake stopped")

"""Intake settings, read from env vars. Every setting has a default."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    poll_seconds: float = 2.0
    max_tries: int = 5  # unexpected errors on one message before it becomes failed
    last_place_min: float = 10.0  # a message without a place uses the sender's place stated this recently
    merge_window_min: float = 10.0  # a message updates the sender's open request whose last message is this recent
    call_timeout_s: float = 45.0  # one model call; a call that takes longer is a failed try
    max_wait_s: float = 90.0  # model work on one message, and how long Ollama may be down, before rows become failed


def load() -> Config:
    return Config(
        poll_seconds=float(os.environ.get("INTAKE_POLL_SECONDS", Config.poll_seconds)),
        max_tries=int(os.environ.get("INTAKE_MAX_TRIES", Config.max_tries)),
        last_place_min=float(os.environ.get("INTAKE_LAST_PLACE_MIN", Config.last_place_min)),
        merge_window_min=float(os.environ.get("INTAKE_MERGE_WINDOW_MIN", Config.merge_window_min)),
        call_timeout_s=float(os.environ.get("INTAKE_CALL_TIMEOUT_S", Config.call_timeout_s)),
        max_wait_s=float(os.environ.get("INTAKE_MAX_WAIT_S", Config.max_wait_s)),
    )

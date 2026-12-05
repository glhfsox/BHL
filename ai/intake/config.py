"""Intake settings, read from env vars. Every setting has a default."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    poll_seconds: float = 2.0
    max_tries: int = 5  # unexpected errors on one message before it becomes failed


def load() -> Config:
    return Config(
        poll_seconds=float(os.environ.get("INTAKE_POLL_SECONDS", Config.poll_seconds)),
        max_tries=int(os.environ.get("INTAKE_MAX_TRIES", Config.max_tries)),
    )

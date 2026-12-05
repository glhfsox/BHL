"""Intake settings, read from env vars. Every setting has a default."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    poll_seconds: float = 2.0


def load() -> Config:
    return Config(poll_seconds=float(os.environ.get("INTAKE_POLL_SECONDS", Config.poll_seconds)))

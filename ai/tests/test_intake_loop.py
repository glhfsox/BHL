"""The intake poll loop starts, ticks and stops cleanly. No model; the process opens an empty temp file."""

import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from intake import config, loop

AI_DIR = Path(__file__).resolve().parent.parent


def test_loop_ticks_until_stopped():
    stop = threading.Event()
    ticks = []

    def on_tick():
        ticks.append(1)
        if len(ticks) == 3:
            stop.set()

    loop.run(stop, poll_seconds=0.01, on_tick=on_tick)
    assert len(ticks) == 3


def test_tick_error_does_not_stop_the_loop():
    stop = threading.Event()
    calls = []

    def on_tick():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        stop.set()

    loop.run(stop, poll_seconds=0.01, on_tick=on_tick)
    assert len(calls) == 2


def test_poll_seconds_from_env(monkeypatch):
    monkeypatch.setenv("INTAKE_POLL_SECONDS", "0.5")
    assert config.load().poll_seconds == 0.5
    monkeypatch.delenv("INTAKE_POLL_SECONDS")
    assert config.load().poll_seconds == 2.0


def test_process_exits_cleanly_on_sigterm(tmp_path):
    proc = subprocess.Popen(
        [sys.executable, "-m", "intake"], cwd=AI_DIR, stderr=subprocess.PIPE, text=True,
        env={"INTAKE_POLL_SECONDS": "0.1", "PATH": "", "PYTHONPATH": "../data/store",
             "BHL_DB_PATH": str(tmp_path / "bhl.db")},
    )
    try:
        deadline = time.monotonic() + 10
        line = ""
        while "intake started" not in line and time.monotonic() < deadline:
            line = proc.stderr.readline()
        assert "intake started" in line
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=5) == 0
        assert "intake stopped" in proc.stderr.read()
    finally:
        proc.kill()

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


def test_loop_waits_as_told_between_ticks():
    stop, waits = threading.Event(), []

    def wait():
        waits.append(1)
        if len(waits) == 2:
            stop.set()
        return 0.01

    loop.run(stop, poll_seconds=60, on_tick=lambda: None, wait=wait)
    assert len(waits) == 2  # poll_seconds=60 would hang the test


def test_backoff_while_ollama_is_down():
    state = loop.State()
    assert state.wait(2) == 2
    waits = []
    for _ in range(5):
        state.down_ticks += 1
        waits.append(state.wait(2))
    assert waits == [2, 4, 8, 10, 10]


def test_time_limits_from_env(monkeypatch):
    assert (config.load().call_timeout_s, config.load().max_wait_s) == (45.0, 90.0)
    monkeypatch.setenv("INTAKE_CALL_TIMEOUT_S", "5")
    monkeypatch.setenv("INTAKE_MAX_WAIT_S", "12")
    assert (config.load().call_timeout_s, config.load().max_wait_s) == (5.0, 12.0)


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


STUB = """#!/usr/bin/env bash
# Stands in for python: the first run crashes, the next ones run until SIGTERM.
trap 'echo stopped >> "$OUT/log"; exit 0' TERM
echo start >> "$OUT/log"
[ "$(grep -c start "$OUT/log")" -eq 1 ] && exit 3
while :; do sleep 0.05; done
"""


def test_start_script_restarts_a_crashed_intake_and_stops_on_sigterm(tmp_path):
    stub = tmp_path / "python"
    stub.write_text(STUB)
    stub.chmod(0o755)
    log = tmp_path / "log"
    proc = subprocess.Popen(
        ["bash", str(AI_DIR / "run-intake.sh")], stderr=subprocess.PIPE, text=True,
        env={"PATH": "/usr/bin:/bin", "INTAKE_PYTHON": str(stub), "INTAKE_RESTART_SECONDS": "0.1", "OUT": str(tmp_path)},
    )
    try:
        deadline = time.monotonic() + 10
        while (not log.exists() or log.read_text().count("start") < 2) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert log.read_text().count("start") == 2  # crashed once, started again
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=5) == 0
        assert "stopped" in log.read_text()  # the running intake got the SIGTERM
        assert "exited with code 3; restarting" in proc.stderr.read()
    finally:
        proc.kill()

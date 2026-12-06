"""Start the whole system with one command, on Windows, Linux or macOS:

    python3 run.py          (Windows: python run.py)
    python3 run.py --ide    the same, but proposals are asked only with /next in the JetBrains IDE chat

It installs what is missing (ai/.venv, frontend/node_modules, the model), creates the store if there is none, then
starts Ollama (unless it already runs), intake, the simulator, the console and the message generator. Without --ide
it also asks the agent for a proposal whenever something can fly; decide it in the console. Ctrl-C stops everything.

The store is $BHL_DB_PATH, default data/var/bhl.db; an existing file is used as it is: delete it to start over.
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
OLLAMA = "http://localhost:11434"
MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
VENV_PYTHON = ROOT / "ai" / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")

# Runs in ai/.venv. A round is asked only after something changed in the store (a new request, a decision, a flight
# report), so an idle system asks no model and writes no events.
AUTO_NEXT = """
import time, store
from agent import cli, state
def newest(db):
    return db.execute("SELECT coalesce(max(id), 0) FROM events").fetchone()[0]
seen = -1
while True:
    db = store.connect()
    go = newest(db) != seen and state.queue(db) and state.drones(db) and not store.open_proposals(db)
    if go:
        cli.main(["next"])
        seen = newest(db)
    db.close()
    time.sleep(3)
"""


def say(text):
    print(f"[run] {text}", flush=True)


def ollama_up():
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/version", timeout=2):
            return True
    except OSError:
        return False


def start(name, command, cwd, env, running):
    # POSIX: an own process group, so that stopping also reaches grandchildren (npm starts node).
    proc = subprocess.Popen([str(c) for c in command], cwd=cwd, env=env, start_new_session=not WINDOWS)
    running.append((name, proc))
    say(f"started {name}")


def stop(running):
    for name, proc in reversed(running):
        if proc.poll() is not None:
            continue
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for name, proc in running:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ide", action="store_true", help="do not ask for proposals: /next in the IDE chat does")
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 (the KB loader needs tomllib)
        sys.exit("run.py needs Python 3.11 or newer.")
    tools = {name: shutil.which(name) for name in ("uv", "npm", "ollama")}
    hints = {"uv": "https://docs.astral.sh/uv/ (or: pip install uv)", "npm": "Node 24+, https://nodejs.org",
             "ollama": "https://ollama.com"}
    if missing := [f"  {name}: {hints[name]}" for name, path in tools.items() if not path]:
        sys.exit("Install first:\n" + "\n".join(missing))

    db = Path(os.environ.get("BHL_DB_PATH") or "data/var/bhl.db")
    db = db if db.is_absolute() else ROOT / db  # every process runs from its own folder
    env = {**os.environ, "BHL_DB_PATH": str(db), "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    ai_env = {**env, "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT / "data" / "store"), env.get("PYTHONPATH")]))}
    running = []
    # a closed terminal or `kill` must stop the children too: they do not get the signal themselves
    for sig in (signal.SIGTERM, *(() if WINDOWS else (signal.SIGHUP,))):
        signal.signal(sig, signal.default_int_handler)
    try:
        if not ollama_up():
            start("ollama", [tools["ollama"], "serve"], ROOT, {**env, "OLLAMA_NUM_PARALLEL": "4"}, running)
            for _ in range(30):
                if ollama_up():
                    break
                time.sleep(1)
            else:
                sys.exit("Ollama did not start within 30 s.")
        else:
            say("Ollama already runs; for full speed it needs OLLAMA_NUM_PARALLEL=4 in its environment")
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=5) as reply:
            have_model = f'"{MODEL}"' in reply.read().decode()
        if not have_model:
            say(f"downloading the model {MODEL} (once, about 5 GB)")
            subprocess.run([tools["ollama"], "pull", MODEL], check=True)

        if not VENV_PYTHON.exists():
            say("installing ai/ dependencies (once)")
            subprocess.run([tools["uv"], "sync"], cwd=ROOT / "ai", check=True)
        if not (ROOT / "frontend" / "node_modules").exists():
            say("installing frontend/ dependencies (once)")
            subprocess.run([tools["npm"], "ci"], cwd=ROOT / "frontend", check=True)

        if db.exists():
            say(f"using the store {db} as it is (delete the file to start over)")
        else:
            say(f"creating the store {db}")
            subprocess.run([sys.executable, "data/kb/load_kb.py"], cwd=ROOT, env=env, check=True)
            subprocess.run([sys.executable, "-m", "store", "init", "--seed", "seed/demo.json"],
                           cwd=ROOT / "data" / "store", env=env, check=True)

        start("intake", [VENV_PYTHON, "-m", "intake"], ROOT / "ai", ai_env, running)
        start("simulator", [sys.executable, "-m", "sim", "sqlite", "--speed", "60"], ROOT / "data" / "simulator", env,
              running)
        start("console", [tools["npm"], "run", "dev", "--", "--open"], ROOT / "frontend", env, running)
        # a message every ~12 s: intake reads one in about 5 s, the default 8 s with bursts outruns it
        start("generator", [sys.executable, "data/generator/gen.py", "live", "--pace", "12"], ROOT, env, running)
        if not args.ide:
            start("agent", [VENV_PYTHON, "-c", AUTO_NEXT], ROOT / "ai", ai_env, running)
        say("all up: the console opens in the browser (http://localhost:5174); Ctrl-C stops everything")

        while True:
            time.sleep(1)
            for name, proc in running:
                if proc.poll() is not None:
                    sys.exit(f"[run] {name} stopped with exit code {proc.returncode}; stopping the rest.")
    except KeyboardInterrupt:
        say("stopping")
    finally:
        stop(running)


if __name__ == "__main__":
    main()

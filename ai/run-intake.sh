#!/usr/bin/env bash
# Start the intake processor. Run `uv sync` in ai/ once before; load the KB and run `store init` first.
# If intake crashes, it starts again after INTAKE_RESTART_SECONDS (default 2). Ctrl-C or SIGTERM stops it for good.
cd "$(dirname "$0")"
export PYTHONPATH="../data/store${PYTHONPATH:+:$PYTHONPATH}"  # the store package (contracts/data/store.md)
python="${INTAKE_PYTHON:-.venv/bin/python}"
stopping=
child=
trap 'stopping=1; [ -n "$child" ] && kill -TERM "$child" 2>/dev/null' INT TERM
while :; do
  "$python" -m intake &
  child=$!
  wait "$child"; code=$?
  while kill -0 "$child" 2>/dev/null; do wait "$child"; code=$?; done  # a signal ended `wait` early
  child=
  [ -n "$stopping" ] || [ "$code" -eq 0 ] && exit 0  # intake exits 0 only when asked to stop
  echo "run-intake: intake exited with code $code; restarting in ${INTAKE_RESTART_SECONDS:-2} s" >&2
  sleep "${INTAKE_RESTART_SECONDS:-2}"
  [ -n "$stopping" ] && exit 0
done

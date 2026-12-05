#!/usr/bin/env bash
# Start the intake processor. Run `uv sync` in ai/ once before; load the KB and run `store init` first.
cd "$(dirname "$0")"
export PYTHONPATH="../data/store${PYTHONPATH:+:$PYTHONPATH}"  # the store package (contracts/data/store.md)
exec .venv/bin/python -m intake

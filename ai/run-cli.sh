#!/usr/bin/env bash
# The operator's commands for a UI, without the IDE: ./run-cli.sh next | outcome … | release … | drone …
# Run `uv sync` in ai/ once before; load the KB and run `store init` first.
cd "$(dirname "$0")"
export PYTHONPATH="../data/store${PYTHONPATH:+:$PYTHONPATH}"  # the store package (contracts/data/store.md)
exec .venv/bin/python -m agent.cli "$@"

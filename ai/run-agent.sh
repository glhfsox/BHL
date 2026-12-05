#!/usr/bin/env bash
# Entry point for ~/.jetbrains/acp.json: the IDE starts this file as a subprocess. Run `uv sync` in ai/ once before.
cd "$(dirname "$0")"
export PYTHONPATH="../data/store${PYTHONPATH:+:$PYTHONPATH}"  # the store package (contracts/data/store.md)
[ -n "${ACP_LOG:-}" ] || exec .venv/bin/python -m agent
# Debug: copy every protocol line, with time and direction, plus the agent's stderr, to the file $ACP_LOG.
tap() { while IFS= read -r line; do printf '%s %s %s\n' "$(date +%T)" "$1" "$line" >>"$ACP_LOG"; printf '%s\n' "$line"; done; }
tap 'IDE>' | .venv/bin/python -m agent 2>>"$ACP_LOG" | tap 'AGT>'

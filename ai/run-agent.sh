#!/usr/bin/env bash
# Entry point for ~/.jetbrains/acp.json: the IDE starts this file as a subprocess. Run `uv sync` in ai/ once before.
cd "$(dirname "$0")" && exec .venv/bin/python -m agent

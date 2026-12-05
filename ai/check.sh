#!/usr/bin/env bash
set -euo pipefail
command -v uv >/dev/null || pip install uv
uv run ruff check .
uv run pytest -q

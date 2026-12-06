#!/usr/bin/env bash
# Fast checks for the operator console: types and unit tests. Runs from frontend/operator.
set -euo pipefail
[ -d node_modules ] || npm ci --no-audit --no-fund
npx tsc --noEmit
npx vitest run

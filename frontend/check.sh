#!/usr/bin/env bash
# Fast checks for ELEOS, the operator console: types and unit tests. Runs from frontend.
set -euo pipefail
[ -d node_modules ] || npm ci --no-audit --no-fund
npx tsc --noEmit
npx vitest run

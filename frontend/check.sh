#!/usr/bin/env bash
set -euo pipefail

if command -v bun >/dev/null 2>&1; then
  bun_command=(bun)
else
  bun_command=(npx --yes bun)
fi

"${bun_command[@]}" install --frozen-lockfile
npm run lint
npm test

#!/usr/bin/env bash
# Knowledge base: the real kb/*.md files load, and the loader rules hold. Stdlib only (Python 3.11+).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -t .

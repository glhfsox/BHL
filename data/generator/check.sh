#!/usr/bin/env bash
# Message generator: labels are exact, the labelled set is current, inbox writes work. Stdlib only (Python 3.11+).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -t .

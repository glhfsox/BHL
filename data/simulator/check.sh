#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -t .
python3 -m sim scenario scenarios/*.json > /dev/null

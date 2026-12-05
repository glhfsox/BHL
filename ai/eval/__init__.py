"""Live checks of the dispatch agent against Ollama, run by hand: `uv run python -m eval.run` from ai/."""

import sys
from pathlib import Path

# The store and the KB loader, imported as their contracts say (the same paths pytest and run-agent.sh use).
sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "data" / folder) for folder in ("store", "kb")]

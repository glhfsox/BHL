# ai/

Local agents. Owners: glhfsox (dispatch agent, operator flow), oshuptar (intake processor, Ollama setup). What each part must do: [OVERVIEW.md](../OVERVIEW.md), sections 4 and 7.

- Stack: Python 3.11+, `uv`, the `agent-client-protocol` SDK, Ollama on `localhost:11434`.
- Setup: `uv sync`. Checks: `./check.sh` (ruff + pytest; needs no network after install and no model).
- `agent/` is the dispatch agent: ACP over stdio, started by the IDE through `run-agent.sh`. Never print to stdout there: stdout carries the protocol.
- To try it in a JetBrains IDE: copy `acp.example.json` to `~/.jetbrains/acp.json` and put the absolute path to `run-agent.sh` in `command`.
- To see the protocol traffic, set `ACP_LOG` to a file path in the `env` of `acp.json`: `run-agent.sh` then appends every line from the IDE (`IDE>`) and from the agent (`AGT>`) with the time, plus the agent's stderr.
- Tests that need the model are not part of `check.sh`.
- `intake/` is the intake processor: a background poller, no ACP, no HTTP API. Start: `uv run python -m intake` (stops on Ctrl-C or SIGTERM). Settings are env vars: `INTAKE_POLL_SECONDS` (default 2).

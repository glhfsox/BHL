# ai/

Local agents. Owners: glhfsox (dispatch agent, operator flow), oshuptar (intake processor, Ollama setup). What each part must do: [OVERVIEW.md](../OVERVIEW.md), sections 4 and 7.

- Stack: Python 3.11+, `uv`, the `agent-client-protocol` SDK, Ollama on `localhost:11434`.
- Setup: `uv sync`. Checks: `./check.sh` (ruff + pytest; needs no network after install and no model).
- `agent/` is the dispatch agent: ACP over stdio, started by the IDE through `run-agent.sh`. Never print to stdout there: stdout carries the protocol.
- To try it in a JetBrains IDE: copy `acp.example.json` to `~/.jetbrains/acp.json` and put the absolute path to `run-agent.sh` in `command`.
- To see the protocol traffic, set `ACP_LOG` to a file path in the `env` of `acp.json`: `run-agent.sh` then appends every line from the IDE (`IDE>`) and from the agent (`AGT>`) with the time, plus the agent's stderr.
- Tests that need the model are not part of `check.sh`.
- `intake/` is the intake processor: a background poller, no ACP, no HTTP API. Start: `./run-intake.sh` from ai/ (puts data/store on PYTHONPATH; restarts intake after a crash, after `INTAKE_RESTART_SECONDS`, default 2; stops on Ctrl-C or SIGTERM), after the KB loader and `store init`. It reads `pending` inbox rows in id order; a request is saved with `store.save_request`, which sets the row `done` in the same transaction; a message the model cannot get right, or the store refuses, becomes `failed`. Time limits and failures (rules in `intake/loop.py`): Ollama refusing the connection or a busy file leaves the row `pending` (attempts + 1, `error` set) and keeps the order, with the wait between ticks doubling up to 10 s; Ollama refusing for `INTAKE_MAX_WAIT_S` (default 90) fails every pending row; any other error (a timeout, an Ollama HTTP error) moves the row behind rows not tried yet, and it becomes `failed` after `INTAKE_MAX_TRIES` (default 5) or once its own model work reaches `INTAKE_MAX_WAIT_S` (queue time does not count); one call stops after `INTAKE_CALL_TIMEOUT_S` (default 45), and a retry starts only if a whole call still fits. Settings are env vars: `BHL_DB_PATH` (the shared file), `INTAKE_POLL_SECONDS` (default 2), `INTAKE_MAX_TRIES` (default 5), `INTAKE_CALL_TIMEOUT_S`, `INTAKE_MAX_WAIT_S`, `INTAKE_LAST_PLACE_MIN` (default 10: a message without a place takes the sender's place stated at most this many minutes before), `INTAKE_MERGE_WINDOW_MIN` (default 10: a message updates the sender's open request whose last message is at most this many minutes old), `OLLAMA_HOST` (default `http://localhost:11434`), `OLLAMA_MODEL` (default `qwen3:8b`). Try extraction on the real model: `uv run python -m intake.extract "<message>"`. Code: `intake/extract.py` (model call), `intake/validate.py` (quotes, numbers, skus checked in code), `intake/process.py` (extract → validate, 2 retries with the errors fed back), `intake/location.py` (place → `x_km, y_km`: coordinates, landmark from the store, offset in 8 directions, or the sender's recent place; else a question), `intake/merge.py` (a repeat updates the sender's request: `set` replaces, `add` sums; the rules are in its docstring), `intake/storage.py` (inbox and store access, ids `R-<n>`, which request a message joins: `find_target`), `intake/loop.py` (the tick). `intake/prompt.py` `DEFAULT` is the prompt in use; it lets the model pick the sku, so `process()` needs the catalog (`items`: sku → name) as well as the aliases.
- Prompt evaluation (T4b, T9): `uv run python -m eval.run_intake --variants <names>` runs the labelled set `eval/intake_set.json` through `process()` (needs Ollama; aliases and catalog come from the KB loader). Results and the chosen prompt: [eval/results.md](eval/results.md).
- Ollama (Docker, `qwen3:8b`, port 11434): [ollama/README.md](ollama/README.md).

## Dispatch agent: commands

| Command | Does |
|---|---|
| `/next` | one round: up to three proposals, each shown as a card with five options (Approve, Skip for now, Drone unavailable, Hold request, Other reason…). After "Other reason…" the next message is the reason |
| `/outcome` | lists flights not finished yet; `/outcome F-7 delivered\|lost\|returned [cause]` reports one as the operator |
| `/hold R-12` | takes a request out of the queue without a card, e.g. one the model keeps failing on (the failed round names it) |
| `/release R-12` | puts a held or skipped request back in the queue |
| `/drone D-3 ready\|maintenance [reason]` | brings a drone back or takes it out |
| `/cancel` | drops the round that waits for a reason |
| `/why R-12` or `/why F-7` | the chain behind a request: its messages, the fields with their quotes, then every event (proposal with score terms and checks and their `kb_ref`, decisions, flights, reports), each with its event id and hash |
| `/report` | the shift so far, from the whole store: requests by state, flights by status, what was delivered and lost, stock, spools, drones |

When a flight ends or goes overdue, the operator's next command first shows its card (the agent remembers, per session, the last event it showed; flights that ended before the session started are in `/report`). On every command the agent also holds, through the store (`request_held`, reason `agent: 2 flights lost to this place`), each request that is not closed and whose place has reached the knowledge base's `loss_limit`, unless the operator has released it since the last loss there: `/release` is the explicit decision to try again, and a further loss needs a new one. The card of a lost flight whose request goes back in the queue says `/next` proposes a retry. A proposal for a place with lost flights says how many and compares itself with the last one there, one line each for drone, spool type and load: `same (…)` or `D-2 → D-3`.

`/next` proposes requests that are `open` or `in_progress`, and (#40) the clear part of a `needs_clarification` request: one with a place, clear items still needed and at least one item named without a quantity (`request_unclear_items`), not held or skipped. Its score counts the unclear items' urgency level too (`kb/triage.md#unclear-items`). Its card says `request R-12 (clear part)` and has one `Unclear:` line per such item with the sender's question; the model is told never to load them. Approve calls `store.split_and_approve` instead of `store.approve_flight`: the flight takes the clear items, R-12 becomes `open`, and the unclear items wait in a new `needs_clarification` request `R-12.1`, which has nothing clear to send and so stays out of the queue until its items get a quantity. If the request was answered while the card was open, the store refuses (`not_needs_clarification`) and the model proposes again.

Events the agent writes: [contracts/ai/events.md](../contracts/ai/events.md). Code: `agent/dispatch.py` (the round and the commands, no ACP), `agent/card.py` (card text), `agent/state.py` (reads), `agent/numbers.py` (score and flight checks, pure), `agent/round.py` (state machine), `agent/prompt.py` (what the model reads: rules, snapshot, check text), `agent/model.py` (the Ollama tool loop).

A UI can decide the same proposals (#71). A decision is written only by `store.decide`: the IDE round calls it with `via: ide`, a UI calls `python -m store decide` (`via: ui`), and a second decision on the same proposal is refused with `already_decided`. While a card is open in the IDE chat the agent looks at `events` every second (`dispatch.POLL_SECONDS`); when the UI has decided it, the agent withdraws the dialog (the SDK sends `$/cancel_request`), says `Decided in the UI: …` and goes on with the round. `./run-cli.sh next` (`agent/cli.py`) runs one round without the IDE: the same `dispatch.play`, with nobody to click, so each proposal waits for the UI's decision, 30 minutes at most (`cli.WAIT_MINUTES`), then the round is cancelled; it asks no model while any proposal is open. `./run-cli.sh outcome|release|drone …` are `/outcome`, `/release`, `/drone`. It prints what the chat would say; unlike `agent/__main__.py`, it may print to stdout.

`/next` asks the model: Ollama at `OLLAMA_HOST`, model `OLLAMA_MODEL` (default `qwen3:8b`), window 6144 tokens per request, thinking off (the queue fits while it has about 15 requests; start Ollama with `OLLAMA_NUM_PARALLEL=4` so that `/next` does not wait for intake: four such windows take 8.6 GB). Each attempt is a new conversation with a fresh snapshot, six replies at most. Each request in the snapshot carries its `fit` (`state.fit`), the flight code would send with a free drone of each type: the lightest spool type whose flight passes every check (a longer one after a flight lost to `fiber_break` at that place; when none passes, the lightest, with its failed checks), the load that fits it (the most points first, items of one level a unit each in turn) and that flight's checks. The model picks the request and the drone and copies the fit into `propose`, so one reply is enough (about 4 s with a short queue, 9 s with 10 requests); it may call `check` on a load it changed for the operator's reason; only the first call of a reply is carried out, and the sixth reply can only be `propose`. A proposal with a failed check goes back to the model once, with the fit; proposed again, the operator sees it as it is. Without Ollama the round ends with "the model did not answer". For tests, `DISPATCH_SCRIPT` (a JSON list of `{"request_id", "drone_id", "spool_type_id", "items": {sku: quantity}}`) replaces the model; each `/next` reads it again and takes them in order.

Live model check, by hand (needs Ollama, not in `check.sh`): `uv run python -m eval.run` plays nine situations on fresh databases through the real round, four rounds at a time (`EVAL_WORKERS`, no more than the server's `OLLAMA_NUM_PARALLEL`), prints PASS/FAIL with seconds (`uv run python -m eval.run 5` plays each five times: the answers differ between runs; `uv run python -m eval.run 5 heavy` only the situations with that word), and unloads the model at the end.

## Try it by hand

```bash
python3 data/kb/load_kb.py                         # from the repo root; DB = data/var/bhl.db unless BHL_DB_PATH is set
                                                   # it refuses a file built from the old ai/tests/kb_stub.sql: delete that file first
cd data/store
python3 -m store init --seed seed/demo.json        # drones D-1..D-4, spools, stock
python3 - <<'PY'
import store
store.save_request(store.connect(), {"id": "R-1", "status": "open", "sender": "Birch-2", "x_km": 4.2, "y_km": 6.1,
    "casualties": 2, "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}]})
PY
(cd ../simulator && python3 -m sim sqlite --speed 600 --echo)   # optional, second terminal: flies approved flights
```

Then start Ollama with the model, restart the agent session and type `/next`.

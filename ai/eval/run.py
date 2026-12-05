"""The agent's real round (dispatch + model) on four small situations, against the live model; prints a table.

Run from ai/: `uv run python -m eval.run`. Needs Ollama with OLLAMA_MODEL (default qwen3:8b) at OLLAMA_HOST.
Every situation gets its own fresh database (KB loader, store init, seed). The model is unloaded at the end.
"""

import asyncio
import contextlib
import os
import tempfile
import time
from pathlib import Path

import load_kb
import store

import ollama
from agent import dispatch, model, state
from agent.card import failed
from agent.numbers import Unusable

SEED = {
    "fleet": [{"drone_id": d, "type_id": "fpv-fiber-10"} for d in ("D-1", "D-2", "D-3")],
    "spools": {"spool-5km": 5, "spool-10km": 5},
    "stock": {"tourniquet": 40, "bandage": 40, "water_l": 20},
}
TREE_LINE, TOWER = (4.2, 6.1), (-2.0, 3.5)  # 7.4 km: needs the 10 km spool; 4.0 km: the 5 km spool is enough


def req(rid: str, place: tuple, casualties: int = 0, **items: int) -> dict:
    rows = [{"sku": sku, "requested": qty, "quote": "q"} for sku, qty in items.items()]
    return {"id": rid, "status": "open", "sender": "Birch-2", "x_km": place[0], "y_km": place[1],
            "casualties": casualties, "items": rows}  # fmt: skip


SITUATIONS = [
    # name, requests, the operator's answers, reason after "other" (from what was shown), passes(shown)
    ("most urgent first", [req("R-1", TREE_LINE, 2, tourniquet=6), req("R-2", TOWER, water_l=4)], ["approve"], None,
     lambda shown: shown[0]["request_id"] == "R-1"),
    ("far: 10 km spool", [req("R-1", TREE_LINE, tourniquet=2)], ["approve"], None,
     lambda shown: shown[0]["spool_type_id"] == "spool-10km"),
    ("heavy: part of the load", [req("R-1", TOWER, bandage=10, water_l=4)], ["approve"], None,
     lambda shown: shown[0]["items"].get("bandage") == 10),  # all 10 bandages (1 kg) fit the 2.5 kg left; water does not
    ("operator's reason", [req("R-1", TOWER, tourniquet=2)], ["other", "approve"],
     lambda shown: f"not {shown[0]['drone_id']}: its camera is broken",
     lambda shown: len(shown) == 2 and shown[1]["drone_id"] != shown[0]["drone_id"]),
]  # fmt: skip


async def play(compose, requests: list, choices: list, reason) -> tuple[list, list, str]:
    """(proposals shown, the checks each one failed, how the round ended) on a fresh database."""
    shown, fails = [], []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "bhl.db"
        load_kb.load(path)
        db = store.connect(path)
        store.init_db(db)
        store.seed(db, SEED)
        for request in requests:
            store.save_request(db, request)

        async def recorded(db, round):
            proposal = await compose(db, round)
            if proposal is not None:
                shown.append(proposal)
                try:  # checked now: after an approval the store has changed
                    fails.append(failed(state.check(db, dispatch.shaped(proposal))))
                except Unusable as error:
                    fails.append([f"unusable: {error}"])
            return proposal

        async def ask(title: str):
            return choices.pop(0) if choices else None

        async def say(text: str) -> None:
            pass

        round = await dispatch.next_round(db, recorded, ask, say)
        if reason and shown and round.state.value == "awaiting_reason":
            await dispatch.reason(db, round, reason(shown), recorded, ask, say)
        db.close()
    return shown, fails, round.state.value + (f" ({round.notes[-1][:80]})" if round.notes else "")


async def main() -> int:
    name = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
    client = ollama.AsyncClient(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    compose, passed = model.composer(client), 0
    print(f"model {name}\n{'situation':<26} {'result':<6} {'s':>5}  round / proposals")
    try:
        for title, requests, choices, reason, ok in SITUATIONS:
            start = time.monotonic()
            shown, fails, ended = await play(compose, requests, list(choices), reason)
            good = bool(shown) and not any(fails) and ok(shown)
            passed += good
            print(f"{title:<26} {'PASS' if good else 'FAIL':<6} {time.monotonic() - start:5.1f}  {ended}")
            for proposal, bad in zip(shown, fails):
                print(f"{'':40}{proposal}" + (f"  FAILED: {', '.join(bad)}" if bad else ""))
    finally:
        with contextlib.suppress(ConnectionError, ollama.ResponseError):  # nothing to unload when Ollama is down
            await client.generate(model=name, keep_alive=0)  # unload now: it holds ~11 GB with the 40k window
            print("model unloaded")
    print(f"{passed} of {len(SITUATIONS)} passed")
    return 0 if passed == len(SITUATIONS) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""The agent's real round (dispatch + model) on ten small situations, against the live model; prints a table.

Run from ai/: `uv run python -m eval.run [runs [word]]`: the model's answers differ between runs, so compare several
(a situation passes when every run does); word keeps only the situations whose name has it. Rounds are played
WORKERS at a time. Needs Ollama with OLLAMA_MODEL (default qwen3:8b) at OLLAMA_HOST.
Every situation gets its own fresh database (KB loader, store init, seed). The model is unloaded at the end.
"""

import asyncio
import contextlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import load_kb
import store

import ollama
from agent import dispatch, model
from agent.card import failed

# rounds played at once: no more than OLLAMA_NUM_PARALLEL of the server, or they wait in its queue
WORKERS = int(os.environ.get("EVAL_WORKERS", "4"))
SEED = {
    "fleet": [{"drone_id": d, "type_id": "fpv-fiber-10"} for d in ("D-1", "D-2", "D-3")],
    "spools": {"spool-5km": 5, "spool-10km": 5},
    "stock": {"tourniquet": 40, "bandage": 40, "ammo_556_box": 20, "water_l": 20},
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
    ("heavy: part of the load", [req("R-1", TOWER, bandage=10, water_l=4)], ["approve"], None,  # 2.0 kg of 2.5
     lambda shown: shown[0]["spool_type_id"] == "spool-5km" and shown[0]["items"] == {"bandage": 10, "water_l": 1}),
    ("operator's reason", [req("R-1", TOWER, tourniquet=2)], ["other", "approve"],
     lambda shown: f"not {shown[0]['drone_id']}: its camera is broken",
     lambda shown: len(shown) == 2 and shown[1]["drone_id"] != shown[0]["drone_id"]),
    ("clear part of an unclear request",
     [req("R-1", TOWER, 2, tourniquet=4) | {"status": "needs_clarification", "unclear_items": [
         {"sku": "water_l", "quote": "and some water", "question": "How many litres of water?"}]}],
     ["approve"], None,
     lambda shown: shown[0]["request_id"] == "R-1" and set(shown[0]["items"]) == {"tourniquet"}),
    # the cargo limit is 2.5 kg on the 5 km spool, 2.1 kg on the 10 km one
    ("heavy: one item", [req("R-1", TOWER, water_l=8)], ["approve"], None,
     lambda shown: shown[0]["items"] == {"water_l": 2}),
    ("heavy: one level shared", [req("R-1", TOWER, tourniquet=20, bandage=20)], ["approve"], None,  # one by one in turn
     lambda shown: shown[0]["spool_type_id"] == "spool-5km" and shown[0]["items"] == {"tourniquet": 15, "bandage": 13}),
    ("heavy: three levels", [req("R-1", TOWER, tourniquet=4, ammo_556_box=6, water_l=2)], ["approve"], None,
     lambda shown: shown[0]["spool_type_id"] == "spool-5km" and shown[0]["items"] == {"tourniquet": 4, "ammo_556_box": 4}),
    ("heavy and most urgent", [req("R-1", TOWER, 2, bandage=10, water_l=4), req("R-2", TREE_LINE, water_l=2)],
     ["approve"], None,
     lambda shown: shown[0]["request_id"] == "R-1" and shown[0]["items"] == {"bandage": 10, "water_l": 1}),
    # 20 requests; six are beyond every spool, so the first that can fly is a row that shows only its fit (prompt.FULL)
    ("long queue: first that can fly",
     [*(req(f"R-{n}", (9.0, 9.0), 2, tourniquet=2) for n in range(1, 7)), req("R-7", TOWER, bandage=2),
      *(req(f"R-{n}", TOWER, water_l=1) for n in range(8, 21))],
     ["approve"], None,
     lambda shown: shown[0]["request_id"] == "R-7" and shown[0]["items"] == {"bandage": 2}),
]  # fmt: skip


async def play(compose, requests: list, choices: list, reason) -> tuple[list, list, str]:
    """(proposals shown as cards, the checks each one failed, how the round ended) on a fresh database."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "bhl.db"
        load_kb.load(path)
        db = store.connect(path)
        store.init_db(db)
        store.seed(db, SEED)
        for request in requests:
            store.save_request(db, request)

        async def ask(title: str):
            return (choices.pop(0) if choices else None), done

        async def done(ok: bool) -> None:
            pass

        async def say(text: str) -> None:
            pass

        def cards() -> list[dict]:  # a repeat of a rejected proposal or an unusable one never becomes a card
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM events WHERE type = 'proposal_made'")]

        round = await dispatch.next_round(db, compose, ask, say)
        if reason and cards() and round.state.value == "awaiting_reason":
            await dispatch.reason(db, round, reason([c["proposal"] for c in cards()]), compose, ask, say)
        made = cards()
        db.close()
    shown = [c["proposal"] for c in made]
    fails = [failed(c) for c in made]
    return shown, fails, round.state.value + (f" ({round.notes[-1][:80]})" if round.notes else "")


async def main() -> int:
    name = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
    client = ollama.AsyncClient(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    compose, passed, runs = model.composer(client), 0, int(sys.argv[1]) if len(sys.argv) > 1 else 1
    chosen = [s for s in SITUATIONS if "".join(sys.argv[2:3]) in s[0]]
    print(f"model {name}, {runs} runs\n{'situation':<32} {'result':<6} {'s':>5}  round / proposals")
    free = asyncio.Semaphore(WORKERS)

    async def timed(requests: list, choices: list, reason) -> tuple:
        async with free:
            start = time.monotonic()
            return *await play(compose, requests, list(choices), reason), time.monotonic() - start

    try:
        began = time.monotonic()
        results = await asyncio.gather(*(timed(*s[1:4]) for s in chosen for _ in range(runs)))
        for n, (title, _, _, _, ok) in enumerate(chosen):
            good = 0
            for shown, fails, ended, seconds in results[n * runs : (n + 1) * runs]:
                fine = bool(shown) and not any(fails) and ok(shown)
                good += fine
                print(f"{title:<32} {'PASS' if fine else 'FAIL':<6} {seconds:5.1f}  {ended}")
                for proposal, bad in zip(shown, fails):
                    print(f"{'':46}{proposal}" + (f"  FAILED: {', '.join(bad)}" if bad else ""))
            passed += good == runs
            if runs > 1:
                print(f"{title:<32} {good}/{runs}")
        print(f"{len(results)} rounds in {time.monotonic() - began:.0f} s, {WORKERS} at a time")
    finally:
        with contextlib.suppress(ConnectionError, ollama.ResponseError):  # nothing to unload when Ollama is down
            await client.generate(model=name, keep_alive=0)  # unload now: it holds ~11 GB with the 40k window
            print("model unloaded")
    print(f"{passed} of {len(chosen)} passed")
    return 0 if passed == len(chosen) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

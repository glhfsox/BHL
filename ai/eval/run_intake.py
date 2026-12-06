"""T4b / T9: run the labelled intake set through `process()` for each prompt variant, score each field, print tables.

Needs Ollama. From ai/:
    uv run python -m eval.run_intake --variants baseline,mode_free,sku_both+few_shot   # run, append rows to --out
    uv run python -m eval.run_intake --report eval/runs/latest.jsonl                   # tables from saved rows
    uv run python -m eval.run_intake --labelled held_out --variants final              # data/generator's labelled set
`final` is the prompt in use (`prompt.DEFAULT`). `--labelled` (held_out, train or all) takes the messages of
contracts/data/labelled-messages.md and also scores the resolved place and the status against the seed's landmarks.
`--workers 4` runs four messages at a time (no more than the server's OLLAMA_NUM_PARALLEL): faster, but `avg s` then
measures a loaded server; the token counts (`in tok`, `out tok`: per message, over all its calls) do not change.
A variant is `baseline` or changes joined with "+" (see CHANGES). Aliases and the catalog come from the real knowledge
base: `data/kb/load_kb.py` loads it into a temporary SQLite file and we read `item_aliases` and `items`; the landmarks
come from the store's demo seed (`python -m store init --seed seed/demo.json`).
"""

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

from intake import location, storage
from intake.extract import Chat, Extraction, ollama_chat, ollama_response
from intake.process import process
from intake.prompt import DEFAULT, Variant
from intake.validate import Draft, Failed, norm

HERE = Path(__file__).parent
REPO = HERE.parents[1]
SET = HERE / "intake_set.json"
LABELLED = REPO / "data/generator/labelled_messages.json"
FIELDS = ["status", "sender", "location", "place", "casualties", "skus", "quantity", "mode", "unknown"]
CHANGES = {
    "baseline": {},
    "mode_free": {"mode": "free"},
    "sku_model": {"sku": "model"},
    "sku_both": {"sku": "both"},
    "no_schema": {"schema_in_prompt": False},
    "few_shot": {"few_shot": 2},
}
# A smaller screen for variants that change the whole prompt: 2–4 cases per category.
CORE = ["p1_formal", "p2_short", "p3_slang", "p5_number_after", "m1_also_more", "m2_not_enough", "m3_make_it",
        "m9_again_repeat", "n1_radio_cut", "n3_no_punctuation", "n6_self_correction", "n7_water_place", "s1_tqs",
        "s4_turnikets", "s5_bandaj", "s7_magazines", "u1_splint", "u5_tents", "c1_no_location", "c3_a_few"]


def variant(name: str) -> Variant:
    if name == "final":
        return DEFAULT
    v = Variant()
    for part in name.split("+"):
        v = replace(v, **CHANGES[part])
    return v


def load_kb() -> tuple[dict[str, str], dict[str, str], dict[str, tuple[float, float]]]:
    """(alias → sku, sku → name, landmark alias → place): the knowledge base through its loader, the landmarks from
    the store's demo seed."""
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "kb.db"
        subprocess.run([sys.executable, str(REPO / "data/kb/load_kb.py"), "--db", str(db)], check=True,
                       capture_output=True)
        subprocess.run([sys.executable, "-m", "store", "init", "--seed", "seed/demo.json"], check=True,
                       capture_output=True, cwd=REPO / "data/store", env={**os.environ, "BHL_DB_PATH": str(db)})
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        aliases, catalog = storage.load_aliases(conn), storage.load_catalog(conn)
        landmarks = storage.load_landmarks(conn)
        conn.close()
    return aliases, catalog, landmarks


def labelled_case(record: dict, landmarks: dict[str, tuple[float, float]]) -> dict:
    """A record of data/generator's labelled set in the shape of `intake_set.json`, plus the place it resolves to."""
    ex, meta = Extraction.model_validate(record["expected"]), record["meta"]
    place = location.resolve(ex, landmarks, None)
    return {"id": record["id"], "cat": meta["kind"], "text": record["text"], "sender": ex.sender,
            "location": location.locate({}, ex, landmarks, None).get("location_note", ex.location),
            "casualties": ex.casualties, "status": meta["status"], "unknown": meta["skus"].count(None),
            "items": {sku: [i.quantity, i.mode] for i, sku in zip(ex.items, meta["skus"]) if sku},
            "place": [place.x_km, place.y_km] if isinstance(place, location.Place) else None}


def callsign(text: str | None) -> str | None:
    return re.sub(r"[^a-z0-9]", "", text.lower()) if text else None


def score(case: dict, result: Draft | Failed, landmarks: dict | None = None) -> dict[str, bool]:
    """Per field: does the result match the label. A `Failed` result gets every field wrong.

    `intake_set.json` has no landmarks: only "no place at all" counts for its status, as it asks "Where are you?".
    A labelled case (it has `place`) is located against `landmarks`, and a repeat has no status of its own (null).
    """
    if isinstance(result, Failed):
        return {f: False for f in FIELDS} | {"all": False}
    r = result.request
    place = location.resolve(result.extraction, (landmarks or {}) if "place" in case else {}, None)
    located = isinstance(place, location.Place) if "place" in case else place != location.WHERE
    status = r["status"] if located else "needs_clarification"
    got = {i["sku"]: i["requested"] for i in r["items"]} | {u["sku"]: None for u in r["unclear_items"]}
    want = {sku: q for sku, (q, _) in case["items"].items()}
    loc = location.locate(r, result.extraction, {}, None)["location_note"]  # "Base" as the one called is no place
    s = {
        "status": case["status"] is None or status == case["status"],
        "sender": callsign(r["sender"]) == callsign(case["sender"]),
        "location": loc is None if case["location"] is None else loc is not None and norm(case["location"]) in norm(loc),
        "place": "place" not in case or case["place"] == (
            [place.x_km, place.y_km] if isinstance(place, location.Place) else None),
        "casualties": r["casualties"] == case["casualties"],
        "skus": set(got) == set(want),
        "quantity": got == want,
        "mode": set(got) == set(want) and all(result.modes.get(sku) == m for sku, (_, m) in case["items"].items()),
        "unknown": len(result.unknown) == case["unknown"],
    }
    return s | {"all": all(s.values())}


def run_case(case: dict, name: str, aliases: dict, catalog: dict, chat: Chat = ollama_chat,
             landmarks: dict | None = None) -> dict:
    replies: list[str] = []
    # Over all calls for this message, as Ollama reports them: prompt and reply tokens, and the seconds spent on each.
    tokens = {"in": 0, "out": 0, "in_s": 0.0, "out_s": 0.0}

    def recording_chat(messages, schema):
        if chat is ollama_chat:
            response = ollama_response(messages, schema)
            tokens["in"] += response.prompt_eval_count or 0
            tokens["out"] += response.eval_count or 0
            tokens["in_s"] += (response.prompt_eval_duration or 0) / 1e9
            tokens["out_s"] += (response.eval_duration or 0) / 1e9
            replies.append(response.message.content)
        else:
            replies.append(chat(messages, schema))
        return replies[-1]

    start = time.monotonic()
    result = process(case["text"], aliases, recording_chat, variant=variant(name), catalog=catalog)
    seconds = time.monotonic() - start
    row = {"variant": name, "id": case["id"], "cat": case["cat"], "seconds": round(seconds, 2), "tokens": tokens,
           "retries": len(replies) - 1, "scores": score(case, result, landmarks), "replies": replies}
    if isinstance(result, Failed):
        row["errors"] = result.errors
    else:
        row["got"] = {**result.request, "modes": result.modes, "unknown": result.unknown}
    return row


def table(rows: list[dict]) -> str:
    by_variant: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_variant[row["variant"]].append(row)
    cats = list(dict.fromkeys(r["cat"] for r in rows))
    head = ["variant", "n", "all", *FIELDS, "failed", "retries", "avg s", "max s", "in tok", "out tok"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name, rs in by_variant.items():
        pct = [f"{100 * sum(r['scores'].get(f, True) for r in rs) / len(rs):.0f}" for f in ["all", *FIELDS]]
        secs = [r["seconds"] for r in rs]
        toks = [f"{sum(r.get('tokens', {}).get(k, 0) for r in rs) / len(rs):.0f}" for k in ("in", "out")]
        lines.append("| " + " | ".join([name, str(len(rs)), *pct, str(sum("errors" in r for r in rs)),
                                        str(sum(r["retries"] for r in rs)), f"{sum(secs) / len(secs):.1f}",
                                        f"{max(secs):.1f}", *toks]) + " |")
    lines += ["", "| variant | " + " | ".join(cats) + " |", "|" + "---|" * (len(cats) + 1)]
    for name, rs in by_variant.items():
        cells = []
        for cat in cats:
            in_cat = [r for r in rs if r["cat"] == cat]
            cells.append(f"{sum(r['scores']['all'] for r in in_cat)}/{len(in_cat)}")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def misses(rows: list[dict]) -> str:
    out = []
    for r in rows:
        if not r["scores"]["all"]:
            wrong = [f for f in FIELDS if not r["scores"].get(f, True)]
            detail = r.get("errors") or {k: r["got"][k] for k in ("status", "sender", "location_note", "casualties",
                                                                   "items", "unclear_items", "modes", "unknown")}
            out.append(f"- {r['variant']} {r['id']}: {', '.join(wrong)} → {json.dumps(detail)}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--variants", default="baseline", help="comma-separated, e.g. baseline,mode_free+few_shot")
    ap.add_argument("--only", help="comma-separated case ids, or \"core\" for CORE")
    ap.add_argument("--cats", help="comma-separated categories, e.g. names,unknown")
    ap.add_argument("--out", default=str(HERE / "runs" / "latest.jsonl"), help="JSONL file rows are appended to")
    ap.add_argument("--report", help="print the tables from this JSONL file and exit")
    ap.add_argument("--labelled", choices=["held_out", "train", "all"],
                    help="run data/generator/labelled_messages.json (this split) instead of intake_set.json")
    ap.add_argument("--workers", type=int, default=1, help="messages run at a time")
    args = ap.parse_args(argv)
    if args.report:
        rows = [json.loads(line) for line in Path(args.report).read_text().splitlines() if line]
        print(table(rows), misses(rows), sep="\n\n")
        return 0
    aliases, catalog, landmarks = load_kb()
    if args.labelled:
        cases = [labelled_case(m, landmarks) for m in json.loads(LABELLED.read_text())
                 if args.labelled in ("all", m["meta"]["split"])]
    else:
        cases = json.loads(SET.read_text())
    if args.only:
        ids = CORE if args.only == "core" else args.only.split(",")
        cases = [c for c in cases if c["id"] in ids]
    if args.cats:
        cases = [c for c in cases if c["cat"] in args.cats.split(",")]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with out.open("a") as f:
        for name in args.variants.split(","):
            print(f"{name}: {asdict(variant(name))}", file=sys.stderr)
            run_case(cases[0], name, aliases, catalog, landmarks=landmarks)  # warm-up, not timed: loads the model
            with ThreadPoolExecutor(args.workers) as pool:
                done = pool.map(lambda case: run_case(case, name, aliases, catalog, landmarks=landmarks), cases)  # noqa: B023
                for case, row in zip(cases, done):
                    rows.append(row)
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    print(f"  {case['id']}: {'ok' if row['scores']['all'] else 'MISS'} {row['seconds']}s",
                          file=sys.stderr)
    print(table(rows), misses(rows), sep="\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

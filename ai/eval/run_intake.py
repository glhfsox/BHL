"""T4b / T9: run the labelled intake set through `process()` for each prompt variant, score each field, print tables.

Needs Ollama. From ai/:
    uv run python -m eval.run_intake --variants baseline,mode_free,sku_both+few_shot   # run, append rows to --out
    uv run python -m eval.run_intake --report eval/runs/latest.jsonl                   # tables from saved rows
A variant is `baseline` or changes joined with "+" (see CHANGES). Aliases and the catalog come from the real knowledge
base: `data/kb/load_kb.py` loads it into a temporary SQLite file and we read `item_aliases` and `items`.
"""

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import asdict, replace
from pathlib import Path

from intake import location
from intake.extract import Chat, ollama_chat
from intake.process import process
from intake.prompt import Variant
from intake.validate import Draft, Failed, norm

HERE = Path(__file__).parent
REPO = HERE.parents[1]
SET = HERE / "intake_set.json"
FIELDS = ["status", "sender", "location", "casualties", "skus", "quantity", "mode", "unknown"]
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
    v = Variant()
    for part in name.split("+"):
        v = replace(v, **CHANGES[part])
    return v


def load_kb() -> tuple[dict[str, str], dict[str, str]]:
    """(alias → sku, sku → name) from the knowledge base files, through the KB loader."""
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "kb.db"
        subprocess.run([sys.executable, str(REPO / "data/kb/load_kb.py"), "--db", str(db)], check=True,
                       capture_output=True)
        conn = sqlite3.connect(db)
        aliases = dict(conn.execute("SELECT alias, sku FROM item_aliases"))
        catalog = dict(conn.execute("SELECT sku, name FROM items ORDER BY sku"))
        conn.close()
    return aliases, catalog


def callsign(text: str | None) -> str | None:
    return re.sub(r"[^a-z0-9]", "", text.lower()) if text else None


def score(case: dict, result: Draft | Failed) -> dict[str, bool]:
    """Per field: does the result match the label. A `Failed` result gets every field wrong."""
    if isinstance(result, Failed):
        return {f: False for f in FIELDS} | {"all": False}
    r = result.request
    # The location step needs the store's landmarks; here only "no place at all" counts, as it asks "Where are you?".
    status = "needs_clarification" if location.resolve(result.extraction, {}, None) == location.WHERE else r["status"]
    got = {i["sku"]: i["requested"] for i in r["items"]} | {u["sku"]: None for u in r["unclear_items"]}
    want = {sku: q for sku, (q, _) in case["items"].items()}
    loc = r["location_note"]
    s = {
        "status": status == case["status"],
        "sender": callsign(r["sender"]) == callsign(case["sender"]),
        "location": loc is None if case["location"] is None else loc is not None and norm(case["location"]) in norm(loc),
        "casualties": r["casualties"] == case["casualties"],
        "skus": set(got) == set(want),
        "quantity": got == want,
        "mode": set(got) == set(want) and all(result.modes.get(sku) == m for sku, (_, m) in case["items"].items()),
        "unknown": len(result.unknown) == case["unknown"],
    }
    return s | {"all": all(s.values())}


def run_case(case: dict, name: str, aliases: dict, catalog: dict, chat: Chat = ollama_chat) -> dict:
    replies: list[str] = []

    def recording_chat(messages, schema):
        replies.append(chat(messages, schema))
        return replies[-1]

    start = time.monotonic()
    result = process(case["text"], aliases, recording_chat, variant=variant(name), catalog=catalog)
    seconds = time.monotonic() - start
    row = {"variant": name, "id": case["id"], "cat": case["cat"], "seconds": round(seconds, 2),
           "retries": len(replies) - 1, "scores": score(case, result), "replies": replies}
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
    head = ["variant", "n", "all", *FIELDS, "failed", "retries", "avg s", "max s"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name, rs in by_variant.items():
        pct = [f"{100 * sum(r['scores'][f] for r in rs) / len(rs):.0f}" for f in ["all", *FIELDS]]
        secs = [r["seconds"] for r in rs]
        lines.append("| " + " | ".join([name, str(len(rs)), *pct, str(sum("errors" in r for r in rs)),
                                        str(sum(r["retries"] for r in rs)), f"{sum(secs) / len(secs):.1f}",
                                        f"{max(secs):.1f}"]) + " |")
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
            wrong = [f for f in FIELDS if not r["scores"][f]]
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
    args = ap.parse_args(argv)
    if args.report:
        rows = [json.loads(line) for line in Path(args.report).read_text().splitlines() if line]
        print(table(rows), misses(rows), sep="\n\n")
        return 0
    cases = json.loads(SET.read_text())
    if args.only:
        ids = CORE if args.only == "core" else args.only.split(",")
        cases = [c for c in cases if c["id"] in ids]
    if args.cats:
        cases = [c for c in cases if c["cat"] in args.cats.split(",")]
    aliases, catalog = load_kb()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with out.open("a") as f:
        for name in args.variants.split(","):
            print(f"{name}: {asdict(variant(name))}", file=sys.stderr)
            run_case(cases[0], name, aliases, catalog)  # warm-up, not timed: loads the model and caches the prompt
            for case in cases:
                rows.append(run_case(case, name, aliases, catalog))
                f.write(json.dumps(rows[-1]) + "\n")
                f.flush()
                print(f"  {case['id']}: {'ok' if rows[-1]['scores']['all'] else 'MISS'} {rows[-1]['seconds']}s",
                      file=sys.stderr)
    print(table(rows), misses(rows), sep="\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

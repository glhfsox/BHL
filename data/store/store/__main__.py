"""python -m store init [--seed FILE] | verify"""
import argparse
import sys

from .db import connect, init_db, verify_chain
from .ops import load_json, seed


def main():
    p = argparse.ArgumentParser(prog="python -m store")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="create store tables (idempotent); KB tables come from data/kb/load_kb.py")
    i.add_argument("--seed", help="JSON with fleet, spools, stock, landmarks (needs the KB loaded first)")
    sub.add_parser("verify", help="check the event hash chain")
    a = p.parse_args()
    conn = connect()
    if a.cmd == "init":
        init_db(conn)
        if a.seed:
            have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            missing = {"items", "drone_types", "spool_types"} - have
            if missing:
                sys.exit(f"KB tables missing ({', '.join(sorted(missing))}): run python3 data/kb/load_kb.py first")
            seed(conn, load_json(a.seed))
        print("store ready")
    else:
        broken = verify_chain(conn)
        print("chain OK" if broken is None else f"chain broken at event {broken}")
        sys.exit(broken is not None)


main()

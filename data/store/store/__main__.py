"""python -m store init [--seed FILE] | verify | recover-inbox | decide | edit-request"""
import argparse
import json
import sqlite3
import sys

from .db import connect, init_db, verify_chain
from .edit import cancel_request, edit_request, merge_request
from .manual import recover_failed_inbox
from .ops import Refused, decide, load_json, seed


def main():
    p = argparse.ArgumentParser(prog="python -m store")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="create store tables (idempotent); KB tables come from data/kb/load_kb.py")
    i.add_argument("--seed", help="JSON with fleet, spools, stock, landmarks (needs the KB loaded first)")
    sub.add_parser("verify", help="check the event hash chain")
    sub.add_parser("recover-inbox", help="save an operator's request from JSON on stdin")
    sub.add_parser("decide", help="record the operator's decision on an open proposal from JSON on stdin (via: ui)")
    sub.add_parser("edit-request", help="edit, merge or cancel a request from JSON on stdin (via: ui)")
    a = p.parse_args()
    conn = connect()
    if a.cmd == "decide":
        try:
            body = json.load(sys.stdin)
            out = decide(conn, body.get("proposal_id"), body.get("decision"), body.get("reason_text", ""), via="ui",
                         changes=body.get("changes"))
            print(json.dumps({"ok": True, **out}))
        except Refused as exc:
            print(json.dumps({"error": exc.reason, "message": exc.detail}))
        except (json.JSONDecodeError, AttributeError):  # not JSON, or not an object
            print(json.dumps({"error": "bad_json"}))
        except sqlite3.Error as exc:  # busy for too long, or not initialised: nothing was written
            print(json.dumps({"error": "store_unavailable", "message": str(exc)}))
        return
    if a.cmd == "edit-request":
        try:
            body = json.load(sys.stdin)
            action, rid = body.get("action"), body.get("request_id")
            if action == "edit":
                out = edit_request(conn, rid, body.get("changes", {}), via="ui", reason_text=body.get("reason_text", ""))
            elif action == "merge":
                out = merge_request(conn, rid, body.get("into"), via="ui")
            elif action == "cancel":
                out = cancel_request(conn, rid, body.get("reason_text"), via="ui")
            else:
                print(json.dumps({"error": "bad_action"}))
                return
            print(json.dumps({"ok": True, **({"request_id": rid} if action == "cancel" else {}), **out}))
        except Refused as exc:
            print(json.dumps({"error": exc.reason, "message": exc.detail}))
        except (json.JSONDecodeError, AttributeError):
            print(json.dumps({"error": "bad_json"}))
        except sqlite3.Error as exc:
            print(json.dumps({"error": "store_unavailable", "message": str(exc)}))
        return
    if a.cmd == "recover-inbox":
        try:
            print(json.dumps({"requestId": recover_failed_inbox(conn, json.load(sys.stdin))}))
        except Refused as exc:
            print(json.dumps({"error": exc.reason, "message": exc.detail}))
        except json.JSONDecodeError:
            print(json.dumps({"error": "bad_json"}))
        except sqlite3.IntegrityError:
            print(json.dumps({"error": "invalid_request", "message": "Check the selected catalog items and quantities."}))
    elif a.cmd == "init":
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

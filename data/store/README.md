# SQLite store

Request queue, fleet, flight register and the event log in the one shared SQLite file (OVERVIEW.md §7, D1–D4). Python 3 stdlib only. Contract and examples: [contracts/data/store.md](../../contracts/data/store.md).

```bash
bash check.sh                                  # unit tests (temp DB, KB tables stubbed from tests/kb_stub.sql)
python3 -m store init                          # create store tables in $BHL_DB_PATH (default data/var/bhl.db)
python3 -m store init --seed seed/demo.json    # + demo fleet, spools, stock, landmarks (KB loaded first)
python3 -m store verify                        # check the event hash chain
python3 -m store decide | edit-request | recover-inbox   # the operator's writes from a UI, JSON on stdin (contract)
```

Layout: `store/schema.sql` (tables, views, triggers) · `store/db.py` (connect, tx, append_event, verify_chain, events_after) · `store/ops.py` (write functions, `Refused`) · `store/edit.py` (operator edits: edit, merge, cancel) · `store/manual.py` (recovery of failed inbox rows) · `seed/demo.json` · `tests/`.

Not here: `inbox` and the KB tables (spdsslg, `data/kb/`); the simulator's adapter that calls `start_flight` / `report_flight` / `mark_overdue` (`data/simulator/sim/sqlite_io.py`).

"""agent.cli: a round and the operator's commands without the IDE, decided by a UI through the store (#71)."""

import asyncio
import json

import store
from storekit import TOWER, proposal, request
from test_dispatch import events, flights, ui

from agent import cli, dispatch


def test_a_round_without_the_ide_goes_on_from_the_uis_decisions(db, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(dispatch, "POLL_SECONDS", 0.01)
    script = tmp_path / "proposals.json"
    script.write_text(json.dumps([proposal(tourniquet=2), proposal("R-2", "D-2", tourniquet=1)]))
    monkeypatch.setenv("DISPATCH_SCRIPT", str(script))
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)

    async def both() -> None:
        await asyncio.gather(cli.next_round(db), ui(db, ("skip",), ("approve",)))

    asyncio.run(asyncio.wait_for(both(), 10))
    assert flights(db) == [("F-1", "R-2", "D-2", "approved")]
    log = events(db, "round_started", "proposal_rejected", "proposal_approved", "round_ended")
    assert [(kind, payload.get("via"), payload.get("attempt")) for kind, payload in log[:3]] == [
        ("round_started", "ui", None), ("proposal_rejected", "ui", 1), ("proposal_approved", "ui", 2),
    ]  # fmt: skip
    assert log[3][1]["state"] == "approved"
    said = capsys.readouterr().out
    assert "NEXT DELIVERY   request R-1" in said and "Decided in the UI: approved, flight F-1 created." in said


def test_next_does_not_ask_the_model_while_a_proposal_is_open(db, capsys) -> None:
    waiting = store.append_event(db, "proposal_made", request_id="R-1", payload={"round_id": "1b8e4fb3", "attempt": 1})
    asyncio.run(cli.next_round(db))
    assert capsys.readouterr().out == f"Proposal {waiting} is open: decide it first.\n"
    assert events(db, "round_started") == []


def test_the_operators_commands_and_their_exit_codes(db, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("BHL_DB_PATH", str(tmp_path / "bhl.db"))
    request(db, "R-1", tourniquet=2)
    store.hold_request(db, "R-1", "operator: hold")
    assert cli.main(["release", "R-1"]) == 0 and not db.execute("SELECT held FROM v_request_state").fetchone()[0]
    assert cli.main(["drone", "D-9", "ready"]) == 1 and "Refused by the store: unknown_drone" in capsys.readouterr().out
    assert cli.main(["launch"]) == 2

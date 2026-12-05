"""The agent answers over stdio the way an ACP client (the IDE) talks to it."""

import asyncio
import json
import os
import sys
from pathlib import Path

import store
from acp import PROTOCOL_VERSION, spawn_agent_process
from acp.interfaces import Client
from acp.schema import AllowedOutcome, DeniedOutcome, RequestPermissionResponse, TextContentBlock
from storekit import TOWER, new_db, proposal, request

AI_DIR = Path(__file__).resolve().parents[1]


class Operator(Client):
    def __init__(self, *choices: str) -> None:
        self.choices, self.said, self.asked, self.closed = list(choices), [], [], []

    def on_connect(self, conn) -> None:
        pass

    async def session_update(self, session_id, update, **kwargs) -> None:
        if getattr(update, "session_update", "") == "agent_message_chunk":
            self.said.append(update.content.text.strip())
        elif getattr(update, "session_update", "") == "tool_call_update":
            self.closed.append(update.status)  # how each dialog's tool call ended

    async def request_permission(self, session_id, tool_call, options, **kwargs) -> RequestPermissionResponse:
        self.asked.append([option.option_id for option in options])
        choice = self.choices.pop(0)  # None: the operator closed the dialog
        if choice is None:
            return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))
        return RequestPermissionResponse(outcome=AllowedOutcome(option_id=choice, outcome="selected"))


def talk(operator: Operator, db_path: Path, *prompts: str, proposals: list | None = None) -> list[str]:
    script = db_path.with_name("proposals.json")
    script.write_text(json.dumps(proposals or []))
    env = {**os.environ, "PYTHONPATH": str(AI_DIR.parent / "data" / "store"), "BHL_DB_PATH": str(db_path)}
    env["OLLAMA_HOST"] = "http://127.0.0.1:9"  # nothing listens there: tests never reach a real model
    if proposals is not None:
        env["DISPATCH_SCRIPT"] = str(script)

    async def run() -> list[str]:
        async with spawn_agent_process(operator, sys.executable, "-m", "agent", cwd=AI_DIR, env=env) as (conn, _):
            await conn.initialize(protocol_version=PROTOCOL_VERSION)
            session = await conn.new_session(cwd=str(AI_DIR))
            stops = []
            for text in prompts:
                answer = await conn.prompt(session_id=session.session_id, prompt=[TextContentBlock(text=text)])
                stops.append(answer.stop_reason)
            return stops

    return asyncio.run(asyncio.wait_for(run(), timeout=30))


def ready(tmp_path) -> Path:
    db = new_db(tmp_path / "bhl.db")
    request(db, "R-1", tourniquet=2)
    db.close()
    return tmp_path / "bhl.db"


def test_next_shows_the_card_asks_and_creates_the_flight(tmp_path) -> None:
    operator = Operator("approve")
    assert talk(operator, ready(tmp_path), "/next", "/outcome", proposals=[proposal(tourniquet=2)]) == ["end_turn"] * 2
    assert operator.asked == [["approve", "skip", "drone_unavailable", "hold", "other"]]
    assert "NEXT DELIVERY   request R-1 → Birch-2" in operator.said[0]
    assert operator.said[1] == "Approved: flight F-1 created." and operator.said[2].startswith("F-1  approved  R-1  D-1")
    assert operator.closed == ["completed"]


def test_an_approval_the_store_refuses_ends_as_a_failed_tool_call(tmp_path) -> None:
    db = new_db(tmp_path / "bhl.db")
    request(db, "R-1", tourniquet=2)
    request(db, "R-2", TOWER, tourniquet=1)
    store.approve_flight(db, "R-2", "D-1", "spool-10km", {"tourniquet": 1})  # D-1 is in the air
    db.close()
    operator = Operator("approve", "approve")
    talk(operator, tmp_path / "bhl.db", "/next", proposals=[proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2)])
    assert "The store refused this flight (drone_not_ready: D-1 is in_flight)" in operator.said[1]
    assert operator.said[-1] == "Approved: flight F-2 created." and operator.closed == ["failed", "completed"]


def test_the_reason_arrives_in_the_next_turn(tmp_path) -> None:
    operator = Operator("other", "approve")
    proposals = [proposal(tourniquet=2), proposal(drone="D-2", tourniquet=2)]
    talk(operator, ready(tmp_path), "/next", "/outcome", "too close to the front", "/release R-1", proposals=proposals)
    assert operator.said[1].startswith("Why not?")
    assert operator.said[2] == "This round waits for your reason: type it, or /cancel."
    assert "attempt 2 of 3" in operator.said[3] and operator.said[4] == "Approved: flight F-1 created."
    assert operator.said[5] == "R-1 is neither held nor skipped: nothing to release."


def test_plain_text_gets_the_command_list_and_next_without_ollama_says_so(tmp_path) -> None:
    operator = Operator()
    talk(operator, ready(tmp_path), "hello", "/next", "/drone D-1")
    assert operator.said[0].startswith("Commands:\n/next")
    assert operator.said[1].startswith("No usable proposal: the model did not answer: Failed to connect to Ollama")
    assert operator.said[2].startswith("Usage: /drone")


def test_a_database_that_is_not_set_up_is_reported_not_a_crash(tmp_path) -> None:
    operator = Operator()
    talk(operator, tmp_path / "empty.db", "/next", "/outcome", proposals=[proposal(tourniquet=2)])
    assert len(operator.said) == 2
    assert all(reply.startswith("The database is not ready (no such table") for reply in operator.said)


def test_a_flight_that_ends_shows_its_card_and_the_second_loss_holds_the_request(tmp_path) -> None:
    path = ready(tmp_path)
    db = store.connect(path)
    store.approve_flight(db, "R-1", "D-1", "spool-10km", {"tourniquet": 2})
    store.report_flight(db, {"flight_id": "F-1", "outcome": "lost", "cause": "fiber_break"})  # before the session: no card
    store.approve_flight(db, "R-1", "D-2", "spool-10km", {"tourniquet": 2})
    db.close()
    operator = Operator()
    talk(operator, path, "/outcome F-2 lost fiber_break", "/report", proposals=[])
    assert operator.said[0] == "F-2 reported lost by the operator. Request R-1 is open; drone D-2 is lost."
    assert operator.said[1].startswith("```\nFLIGHT LOST   F-2 → Birch-2 · request R-1")
    assert "Next:      R-1 is on hold: 2 flights lost to its place. The agent will not propose it" in operator.said[1]
    assert "Requests:  1 open; on hold 1" in operator.said[2] and len(operator.said) == 3  # F-1 ended before: no card


class Elsewhere(Operator):
    """The dialog stays open while a UI decides the card (#71); the agent then withdraws it with $/cancel_request."""

    def __init__(self, db_path: Path) -> None:
        super().__init__()
        self.db_path, self.withdrawn = db_path, False

    async def request_permission(self, session_id, tool_call, options, **kwargs) -> RequestPermissionResponse:
        db = store.connect(self.db_path)
        store.decide(db, store.open_proposals(db)[0]["id"], "approve", via="ui")
        db.close()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.withdrawn = True
            raise
        raise AssertionError("the dialog was never withdrawn")


def test_a_card_decided_in_the_ui_is_withdrawn_from_the_ide(tmp_path) -> None:
    operator = Elsewhere(ready(tmp_path))
    assert talk(operator, operator.db_path, "/next", proposals=[proposal(tourniquet=2)]) == ["end_turn"]
    assert operator.withdrawn and operator.closed == ["completed"]  # approved there: not an error here
    assert operator.said[-1] == "Decided in the UI: approved, flight F-1 created."

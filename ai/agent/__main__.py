"""Dispatch agent: ACP over stdio. Run from ai/ with data/store on PYTHONPATH (run-agent.sh does both)."""

import asyncio
import os
import sqlite3
import traceback
from functools import partial
from typing import Any
from uuid import uuid4

import store
from acp import PROTOCOL_VERSION, Agent, InitializeResponse, NewSessionResponse, PromptResponse, run_agent
from acp.interfaces import Client
from acp.schema import (
    AgentMessageChunk,
    AllowedOutcome,
    AvailableCommand,
    AvailableCommandsUpdate,
    Implementation,
    PermissionOption,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)

from . import dispatch, model
from .numbers import KBError
from .round import State

COMMANDS = {
    "next": "Propose the next delivery: up to three proposals, you approve or reject each",
    "outcome": "List unfinished flights, or report one: /outcome F-7 delivered|lost|returned [cause]",
    "hold": "Take a request out of the queue: /hold R-12",
    "release": "Put a held or skipped request back in the queue: /release R-12",
    "drone": "Bring a drone back or take it out: /drone D-3 ready|maintenance [reason]",
    "cancel": "Drop the round that waits for your reason",
    "why": "Where a request or flight came from, step by step: /why R-12 or /why F-7",
    "report": "The shift so far: requests, flights, delivered, lost, stock, drones",
}
HELP = "Commands:\n" + "\n".join(f"/{name} — {text}" for name, text in COMMANDS.items())
NOT_READY = (
    "The database is not ready ({error}). Load the knowledge base, then run "
    "`python3 -m store init --seed seed/demo.json` in data/store."
)


class DispatchAgent(Agent):
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()
        self._db: sqlite3.Connection | None = None
        self._waiting: dict[str, tuple] = {}  # session id -> (round, compose) while the operator types a reason
        self._seen: dict[str, int] = {}  # session id -> the last event id whose flight card the operator has seen

    def on_connect(self, conn: Client) -> None:
        self._conn = conn

    async def initialize(self, protocol_version: int, **kwargs: Any) -> InitializeResponse:
        return InitializeResponse(
            protocol_version=PROTOCOL_VERSION,
            agent_info=Implementation(name="resupply-dispatch", version="0.2.0"),
        )

    async def new_session(self, cwd: str, **kwargs: Any) -> NewSessionResponse:
        session_id = uuid4().hex
        try:  # flights that end from now on get a card; earlier ones are in /report
            self._db = self._db or store.connect()
            self._seen[session_id] = dispatch.last_event(self._db)
        except sqlite3.Error:
            pass  # not ready yet: the first command starts the count
        task = asyncio.create_task(self._advertise(session_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return NewSessionResponse(session_id=session_id)

    async def _say(self, session_id: str, text: str) -> None:
        await self._conn.session_update(
            session_id=session_id, update=AgentMessageChunk(content=TextContentBlock(text=text + "\n\n"))
        )

    async def _advertise(self, session_id: str) -> None:
        # shortcut: waits so the client gets the session id first; the SDK has no "after response" hook
        await asyncio.sleep(0.2)
        commands = [AvailableCommand(name=name, description=text) for name, text in COMMANDS.items()]
        await self._conn.session_update(session_id=session_id, update=AvailableCommandsUpdate(available_commands=commands))

    async def _ask(self, session_id: str, title: str):
        """The permission dialog with the five options: (option id or None when cancelled, done(ok) for an approval)."""
        call_id = uuid4().hex
        await self._conn.session_update(
            session_id=session_id,
            update=ToolCallStart(tool_call_id=call_id, title=title, kind="execute", status="pending"),
        )
        try:
            answer = await self._conn.request_permission(
                session_id=session_id,
                tool_call=ToolCallUpdate(tool_call_id=call_id, title=title),
                options=[
                    PermissionOption(option_id=key, name=name, kind="allow_once" if key == "approve" else "reject_once")
                    for key, name in dispatch.OPTIONS.items()
                ],
            )
        except asyncio.CancelledError as withdrawn:  # decided on the other side (#71): the SDK sends $/cancel_request
            # an approval there must not look like an error here
            status = "completed" if dispatch.APPROVED_ELSEWHERE in withdrawn.args else "failed"
            await self._conn.session_update(session_id=session_id, update=ToolCallProgress(tool_call_id=call_id, status=status))
            raise
        choice = answer.outcome.option_id if isinstance(answer.outcome, AllowedOutcome) else None

        async def done(ok: bool) -> None:  # an approval is complete only once the store has created the flight
            status = "completed" if ok else "failed"
            await self._conn.session_update(session_id=session_id, update=ToolCallProgress(tool_call_id=call_id, status=status))

        if choice != "approve":
            await done(False)
        return choice, done

    async def prompt(self, session_id: str, prompt: list[Any], **kwargs: Any) -> PromptResponse:
        text = " ".join(block.text for block in prompt if getattr(block, "type", "") == "text").strip()
        say = partial(self._say, session_id)
        stop = "end_turn"
        try:
            self._db = self._db or store.connect()
            self._seen.setdefault(session_id, dispatch.last_event(self._db))
            await self._flight_cards(session_id, say)
            stop = await self._turn(session_id, text, say)
            await self._flight_cards(session_id, say)  # flights that ended while the operator was deciding
        except store.Refused as refusal:
            await say(f"Refused by the store: {refusal}.")
        except KBError as error:
            await say(f"The knowledge base and the agent disagree: {error}.")
        except sqlite3.OperationalError as error:
            busy = "locked" in str(error) or "busy" in str(error)
            await say("The database is busy, try again." if busy else NOT_READY.format(error=error))
        except Exception as error:  # noqa: BLE001  a bug or an unreadable KB: the IDE would show a bare "Internal error"
            traceback.print_exc()  # stderr, never stdout
            await say(f"Internal error, the command was not finished: {error!r}.")
        return PromptResponse(stop_reason=stop)

    async def _flight_cards(self, session_id: str, say) -> None:
        cards, self._seen[session_id] = dispatch.reports(self._db, self._seen[session_id])
        for text in cards:
            await say(text)

    async def _turn(self, session_id: str, text: str, say) -> str:
        db, ask = self._db, partial(self._ask, session_id)
        command, _, arg = text.partition(" ")
        arg = arg.strip()
        if session_id in self._waiting:
            round, compose = self._waiting[session_id]
            if command == "/cancel":
                del self._waiting[session_id]
                await dispatch.cancel(db, round, say)
            elif not text or text.startswith("/"):
                await say("This round waits for your reason: type it, or /cancel.")
            else:
                del self._waiting[session_id]
                try:
                    await dispatch.reason(db, round, text, compose, ask, say)
                except Exception:
                    await say("This round is dropped: /next starts a new one.")
                    raise
                return self._after(session_id, round, compose)
        elif command == "/next":
            path = os.environ.get("DISPATCH_SCRIPT")  # a JSON file of proposals instead of the model, for tests
            compose = dispatch.scripted(path) if path else model.composer()
            round = await dispatch.next_round(db, compose, ask, say)
            return self._after(session_id, round, compose)
        elif command == "/outcome":
            await say(dispatch.outcome(db, arg))
        elif command == "/hold":
            await say(dispatch.hold(db, arg))
        elif command == "/release":
            await say(dispatch.release(db, arg))
        elif command == "/drone":
            await say(dispatch.drone(db, arg))
        elif command == "/why":
            await say(dispatch.why(db, arg))
        elif command == "/report":
            await say(dispatch.report(db))
        elif command == "/cancel":
            await say("No round is waiting.")
        else:
            await say(HELP)
        return "end_turn"

    def _after(self, session_id: str, round, compose) -> str:
        if round.state is State.AWAITING_REASON:
            self._waiting[session_id] = (round, compose)
        return "cancelled" if round.state is State.CANCELLED else "end_turn"


if __name__ == "__main__":
    asyncio.run(run_agent(DispatchAgent()))

"""Dispatch agent: ACP over stdio. Run from ai/: python -m agent"""

import asyncio
from typing import Any
from uuid import uuid4

from acp import PROTOCOL_VERSION, Agent, InitializeResponse, NewSessionResponse, PromptResponse, run_agent
from acp.interfaces import Client
from acp.schema import (
    AgentMessageChunk,
    AllowedOutcome,
    AvailableCommand,
    AvailableCommandsUpdate,
    ContentToolCallContent,
    Implementation,
    PermissionOption,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)

COMMANDS = {
    "permit": "Spike: ask the operator to approve a sample delivery",
    "card": "Spike: show a sample proposal card",
    "later": "Spike: send one more message N seconds after the turn ends (default 5)",
}

# The sample card from OVERVIEW.md, section 5.
CARD = """```
NEXT DELIVERY   request R-12 → Birch-2
Send:      4 tourniquets, 2 L water   (asked 6 and 4 L: partial, drone limit 2.5 kg)
Why first: tourniquets, life-saving +100 · 2 wounded +20 · waiting 14 min +7 = 127   [kb/triage.md §2]
Checks:    weight 2.4 of 2.5 kg OK · battery OK · fiber 7.2 of 10 km OK · stock OK
Sources:   inbox 14 · stock: tourniquets 40 → 36
Approve?   yes / no
```"""


class DispatchAgent(Agent):
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()

    def on_connect(self, conn: Client) -> None:
        self._conn = conn

    async def initialize(self, protocol_version: int, **kwargs: Any) -> InitializeResponse:
        return InitializeResponse(
            protocol_version=PROTOCOL_VERSION,
            agent_info=Implementation(name="resupply-dispatch", version="0.1.0"),
        )

    async def new_session(self, cwd: str, **kwargs: Any) -> NewSessionResponse:
        session_id = uuid4().hex
        self._spawn(self._advertise(session_id))
        return NewSessionResponse(session_id=session_id)

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _say(self, session_id: str, text: str, delay: float = 0) -> None:
        await asyncio.sleep(delay)
        await self._conn.session_update(
            session_id=session_id, update=AgentMessageChunk(content=TextContentBlock(text=text))
        )

    async def _advertise(self, session_id: str) -> None:
        # shortcut: waits so the client gets the session id first; the SDK has no "after response" hook
        await asyncio.sleep(0.2)
        commands = [AvailableCommand(name=name, description=text) for name, text in COMMANDS.items()]
        await self._conn.session_update(session_id=session_id, update=AvailableCommandsUpdate(available_commands=commands))

    async def prompt(self, session_id: str, prompt: list[Any], **kwargs: Any) -> PromptResponse:
        text = " ".join(block.text for block in prompt if getattr(block, "type", "") == "text").strip()
        command, _, arg = text.partition(" ")
        if command == "/permit":
            reply = await self._permit(session_id)
        elif command == "/card":
            reply = CARD
        elif command == "/later":
            reply = self._later(session_id, arg)
        else:
            reply = f"echo: {text}"
        await self._say(session_id, reply)
        return PromptResponse(stop_reason="end_turn")

    def _later(self, session_id: str, arg: str) -> str:
        try:
            seconds = float(arg or 5)
        except ValueError:
            seconds = -1
        if not 0 <= seconds <= 60:  # also false for nan
            return "Usage: /later [seconds], a number from 0 to 60"
        self._spawn(self._say(session_id, f"Late message, sent {seconds:g} s after the turn ended.", delay=seconds))
        return f"Turn ends now; one more message follows in {seconds:g} s."

    async def _permit(self, session_id: str) -> str:
        call_id, title = uuid4().hex, "Send 4 tourniquets to Birch-2"
        await self._conn.session_update(
            session_id=session_id,
            update=ToolCallStart(
                tool_call_id=call_id,
                title=title,
                kind="execute",
                status="pending",
                content=[ContentToolCallContent(content=TextContentBlock(text="stock: tourniquets 40 -> 36"))],
            ),
        )
        answer = await self._conn.request_permission(
            session_id=session_id,
            tool_call=ToolCallUpdate(tool_call_id=call_id, title=title),
            options=[
                PermissionOption(option_id="approve", name="Approve", kind="allow_once"),
                PermissionOption(option_id="reject", name="Reject", kind="reject_once"),
            ],
        )
        approved = isinstance(answer.outcome, AllowedOutcome) and answer.outcome.option_id == "approve"
        await self._conn.session_update(
            session_id=session_id,
            update=ToolCallProgress(tool_call_id=call_id, status="completed" if approved else "failed"),
        )
        return "Approved: flight created." if approved else "Rejected: nothing changed."


if __name__ == "__main__":
    asyncio.run(run_agent(DispatchAgent()))

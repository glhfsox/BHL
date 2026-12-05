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

COMMANDS = {"permit": "Spike: ask the operator to approve a sample delivery"}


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
        task = asyncio.create_task(self._advertise(session_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return NewSessionResponse(session_id=session_id)

    async def _advertise(self, session_id: str) -> None:
        # shortcut: waits so the client gets the session id first; the SDK has no "after response" hook
        await asyncio.sleep(0.2)
        commands = [AvailableCommand(name=name, description=text) for name, text in COMMANDS.items()]
        await self._conn.session_update(session_id=session_id, update=AvailableCommandsUpdate(available_commands=commands))

    async def prompt(self, session_id: str, prompt: list[Any], **kwargs: Any) -> PromptResponse:
        text = " ".join(block.text for block in prompt if getattr(block, "type", "") == "text").strip()
        reply = await self._permit(session_id) if text.startswith("/permit") else f"echo: {text}"
        await self._conn.session_update(
            session_id=session_id, update=AgentMessageChunk(content=TextContentBlock(text=reply))
        )
        return PromptResponse(stop_reason="end_turn")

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

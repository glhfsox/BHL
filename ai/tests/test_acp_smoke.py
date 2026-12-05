"""The agent answers over stdio the way an ACP client (the IDE) talks to it."""

import asyncio
import sys
from pathlib import Path

import pytest
from acp import PROTOCOL_VERSION, spawn_agent_process
from acp.interfaces import Client
from acp.schema import AllowedOutcome, RequestPermissionResponse, TextContentBlock

AI_DIR = Path(__file__).resolve().parents[1]


class Operator(Client):
    def __init__(self, choice: str) -> None:
        self.choice, self.said, self.asked = choice, [], []

    def on_connect(self, conn) -> None:
        pass

    async def session_update(self, session_id, update, **kwargs) -> None:
        if getattr(update, "session_update", "") == "agent_message_chunk":
            self.said.append(update.content.text)

    async def request_permission(self, session_id, tool_call, options, **kwargs) -> RequestPermissionResponse:
        self.asked.append([option.option_id for option in options])
        return RequestPermissionResponse(outcome=AllowedOutcome(option_id=self.choice, outcome="selected"))


async def talk(operator: Operator, *prompts: str) -> None:
    async with spawn_agent_process(operator, sys.executable, "-m", "agent", cwd=AI_DIR) as (conn, _):
        await conn.initialize(protocol_version=PROTOCOL_VERSION)
        session = await conn.new_session(cwd=str(AI_DIR))
        for text in prompts:
            await conn.prompt(session_id=session.session_id, prompt=[TextContentBlock(text=text)])


@pytest.mark.parametrize(("choice", "expected"), [("approve", "Approved"), ("reject", "Rejected")])
def test_echo_and_permission(choice: str, expected: str) -> None:
    operator = Operator(choice)
    asyncio.run(asyncio.wait_for(talk(operator, "hello", "/permit"), timeout=20))
    assert operator.said[0] == "echo: hello"
    assert operator.asked == [["approve", "reject"]]
    assert operator.said[1].startswith(expected)

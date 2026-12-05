"""The Ollama tool loop with a fake client: what it sends, how it reads replies, when it gives up."""

import asyncio
import re

import pytest
from storekit import TOWER, proposal, request

from agent import model
from agent.numbers import ModelDown, Unusable
from agent.round import Round
from ollama import ChatResponse, Message, ResponseError


def call(name: str, args: dict) -> Message.ToolCall:
    return Message.ToolCall(function=Message.ToolCall.Function(name=name, arguments=args))


def reply(*calls: Message.ToolCall, text: str = "", tokens: int = 1000) -> ChatResponse:
    return ChatResponse(message=Message(role="assistant", content=text, tool_calls=list(calls) or None),
                        prompt_eval_count=tokens)  # fmt: skip


class Fake:
    """Answers chat() with the given replies in order; an exception in the list is raised instead."""

    def __init__(self, *replies) -> None:
        self.replies, self.requests = list(replies), []

    async def chat(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        answer = self.replies.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def compose(db, fake: Fake):
    return asyncio.run(model.composer(fake)(db, Round("r1")))


def test_check_then_propose(db) -> None:
    request(db, "R-1", TOWER, tourniquet=2)
    first, final = proposal(spool="spool-5km", tourniquet=2), proposal(tourniquet=2)
    fake = Fake(reply(call("check", first)), reply(call("propose", final)))
    assert compose(db, fake) == final
    sent = fake.requests[0]
    assert sent["think"] is False and sent["options"] == {"num_ctx": 6144, "temperature": 0}
    assert [t["function"]["name"] for t in sent["tools"]] == ["check", "propose"]
    assert sent["messages"][1]["content"].startswith("The store as it is now.")
    answer = fake.requests[1]["messages"][-1]
    assert answer["role"] == "tool" and answer["content"] == "stock FAILED (on hand: 0 spool-5km)"


def test_words_before_a_call_are_not_sent_back(db) -> None:
    request(db, "R-1", TOWER, tourniquet=2)
    first = proposal(spool="spool-5km", tourniquet=2)
    fake = Fake(reply(call("check", first), text="Let me check D-1."), reply(call("propose", proposal(tourniquet=2))))
    compose(db, fake)
    turn = fake.requests[1]["messages"][2]  # qwen3's template would show only the words and drop the call
    assert turn["role"] == "assistant" and "content" not in turn
    assert [c.function.arguments for c in turn["tool_calls"]] == [first]


def test_a_check_with_an_unknown_id_is_answered_not_raised(db) -> None:
    request(db, "R-1", tourniquet=2)
    fake = Fake(reply(call("check", proposal(drone="D-9", tourniquet=2))), reply(call("propose", proposal(tourniquet=2))))
    compose(db, fake)
    assert fake.requests[1]["messages"][-1]["content"] == "cannot check: unknown drone 'D-9'"


FIT = '{"spool_type_id":"spool-10km","items":{"water_l":2},"left_behind":{"water_l":6},"checks":"all checks passed"}'


def test_the_snapshot_carries_the_flight_code_would_send(db) -> None:
    request(db, "R-1", TOWER, water_l=8)
    fake = Fake(reply(call("propose", proposal(water_l=2))))
    assert compose(db, fake) == proposal(water_l=2)  # one reply: nothing to work out
    assert f'"fit":{{"fpv-fiber-10":{FIT}}}' in fake.requests[0]["messages"][1]["content"]


def test_a_proposal_with_a_failed_check_goes_back_to_the_model_once(db) -> None:
    request(db, "R-1", TOWER, water_l=8)
    heavy = proposal(water_l=8)
    fake = Fake(reply(call("propose", heavy)), reply(call("propose", heavy)))
    assert compose(db, fake) == heavy  # the second time the operator sees it, with the failed check on the card
    answer = fake.requests[1]["messages"][-1]["content"]
    assert answer == (
        f"weight 8.9 of 3 kg FAILED\nThe fit is R-1 with D-1: {FIT}\n"
        "Propose that. Propose the same again to send it anyway."
    )


def test_a_failed_proposal_for_an_unknown_drone_goes_back_without_a_fit(db) -> None:
    request(db, "R-1", TOWER, water_l=8)
    fake = Fake(reply(call("propose", proposal(drone="D-9", water_l=2))), reply(call("propose", proposal(water_l=2))))
    assert compose(db, fake) == proposal(water_l=2)
    answer = fake.requests[1]["messages"][-1]["content"]
    assert answer == "cannot check: unknown drone 'D-9'\nPropose the same again to send it anyway."


def test_only_the_first_call_of_a_reply_is_carried_out(db) -> None:
    request(db, "R-1", TOWER, water_l=8)
    first = [call("check", proposal(water_l=3)), call("propose", proposal(water_l=3))]
    fake = Fake(reply(*first), reply(call("propose", proposal(water_l=2))))
    assert compose(db, fake) == proposal(water_l=2)  # the proposal sent with check could not have read its answer
    turn = fake.requests[1]["messages"][2]
    assert [c.function.name for c in turn["tool_calls"]] == ["check"]


def test_the_last_reply_can_only_be_the_proposal(db) -> None:
    request(db, "R-1", tourniquet=2)
    fake = Fake(*[reply(call("check", proposal(tourniquet=1)))] * model.MAX_REPLIES)
    with pytest.raises(Unusable) as error:
        compose(db, fake)
    assert [[t["function"]["name"] for t in sent["tools"]] for sent in fake.requests[-2:]] == [
        ["check", "propose"],
        ["propose"],
    ]
    assert error.value.request_id == "R-1"  # dispatch tells the operator which request to /hold


def test_an_empty_queue_does_not_ask_the_model(db) -> None:
    assert compose(db, Fake()) is None


@pytest.mark.parametrize(
    ("replies", "message"),
    [
        ([reply(text="I cannot decide")], "answered in words instead of calling propose: 'I cannot decide'"),
        (
            [ResponseError('error parsing tool call: raw=\'{"name": "check"\'', 500)],
            "the tool call could not be read: error parsing tool call",
        ),
        (
            [reply(call("check", proposal(tourniquet=1)))] * (model.MAX_REPLIES - 1)
            + [reply(call("check", proposal(spool="spool-5km", tourniquet=2)))],
            (
                'no proposal after 6 replies; the last check was {"request_id":"R-1","drone_id":"D-1",'
                '"spool_type_id":"spool-5km","items":{"tourniquet":2}}: fiber 8.887 of 5 km FAILED\n'
                    "stock FAILED (on hand: 0 spool-5km)"
            ),
        ),
    ],
)
def test_no_proposal_is_the_models_mistake(db, replies: list, message: str) -> None:
    request(db, "R-1", tourniquet=2)
    with pytest.raises(Unusable, match=re.escape(message)):
        compose(db, Fake(*replies))


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (ConnectionError("Failed to connect to Ollama"), "Failed to connect to Ollama"),
        (ResponseError("model 'qwen3:8b' not found", 404), "not found"),
        (reply(call("propose", proposal(tourniquet=2)), tokens=model.NUM_CTX - model.ROOM), "does not fit the model's window"),
    ],
)
def test_a_model_that_cannot_be_asked_is_model_down(db, answer, message: str) -> None:
    request(db, "R-1", tourniquet=2)
    with pytest.raises(ModelDown, match=message):
        compose(db, Fake(answer))


def test_a_slow_model_is_model_down(db, monkeypatch) -> None:
    request(db, "R-1", tourniquet=2)
    monkeypatch.setattr(model, "TIMEOUT_S", 0.01)

    class Slow(Fake):
        async def chat(self, **kwargs):
            await asyncio.sleep(1)

    with pytest.raises(ModelDown, match="no answer within"):
        compose(db, Slow())

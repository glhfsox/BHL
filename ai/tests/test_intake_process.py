"""One call per message; the retry loop only for a reply that is not JSON. A fake model returns the given replies."""

import json
from pathlib import Path

from intake.aliases_stub import ALIASES
from intake.process import process
from intake.prompt import Variant
from intake.validate import Draft, Failed

CLEAR = json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())[0]
GOOD = json.dumps(CLEAR["expected"])
BAD_NUMBER = json.dumps({**CLEAR["expected"], "casualties": 5})


def fake_chat(*replies: str):
    calls = []

    def chat(messages, schema):
        calls.append(list(messages))
        return replies[len(calls) - 1]

    return chat, calls


def test_good_reply_needs_one_call():
    chat, calls = fake_chat(GOOD)
    assert isinstance(process(CLEAR["text"], ALIASES, chat, variant=Variant()), Draft)
    assert len(calls) == 1


def test_a_wrong_number_costs_no_second_call():
    chat, calls = fake_chat(BAD_NUMBER, GOOD)
    result = process(CLEAR["text"], ALIASES, chat, variant=Variant())
    assert isinstance(result, Draft) and result.request["casualties"] == 2  # read from "two wounded"
    assert len(calls) == 1


def test_bad_json_is_retried_with_the_reply_and_the_error():
    chat, calls = fake_chat("not json", GOOD)
    assert isinstance(process(CLEAR["text"], ALIASES, chat, variant=Variant()), Draft)
    assert [m["role"] for m in calls[1]] == ["system", "user", "assistant", "user"]
    assert calls[1][2]["content"] == "not json" and "JSON schema" in calls[1][3]["content"]


def test_three_bad_replies_fail_with_the_last_errors():
    chat, calls = fake_chat("not json", "{}", "not json")
    result = process(CLEAR["text"], ALIASES, chat, variant=Variant())
    assert isinstance(result, Failed)
    assert len(calls) == 3
    assert "JSON schema" in result.errors[0]

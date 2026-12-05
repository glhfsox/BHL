"""The retry loop with a fake model that returns the given replies in order."""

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


def test_retry_fixes_a_bad_number_and_feeds_the_error_back():
    chat, calls = fake_chat(BAD_NUMBER, GOOD)
    result = process(CLEAR["text"], ALIASES, chat, variant=Variant())
    assert isinstance(result, Draft) and result.request["casualties"] == 2
    second = calls[1]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "user"]
    assert second[2]["content"] == BAD_NUMBER
    assert "casualties" in second[3]["content"] and "does not match" in second[3]["content"]


def test_bad_json_is_retried():
    chat, calls = fake_chat("not json", GOOD)
    assert isinstance(process(CLEAR["text"], ALIASES, chat, variant=Variant()), Draft)
    assert "JSON schema" in calls[1][3]["content"]


def test_three_bad_replies_fail_with_the_last_errors():
    chat, calls = fake_chat(BAD_NUMBER, "not json", BAD_NUMBER)
    result = process(CLEAR["text"], ALIASES, chat, variant=Variant())
    assert isinstance(result, Failed)
    assert len(calls) == 3
    assert "does not match" in result.errors[0]

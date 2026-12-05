"""Extraction with a fake model: the fake returns the saved reply for each fixture message. No Ollama needed."""

import json
from pathlib import Path

import pytest

from agent.model import NUM_CTX
from intake import extract as ex

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())


def fake_chat(reply: str, calls: list | None = None):
    def chat(messages, schema):
        if calls is not None:
            calls.append((messages, schema))
        return reply

    return chat


@pytest.mark.parametrize("case", FIXTURES, ids=[c["id"] for c in FIXTURES])
def test_fixture_reply_parses(case):
    result = ex.extract(case["text"], fake_chat(json.dumps(case["expected"])))
    assert result.model_dump() == case["expected"]


def test_model_sees_only_the_prompt_and_the_message():
    calls = []
    text = FIXTURES[0]["text"]
    ex.extract(text, fake_chat(json.dumps(FIXTURES[0]["expected"]), calls))
    [(messages, schema)] = calls
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == text
    assert schema == ex.SCHEMA
    assert json.dumps(ex.SCHEMA) in messages[0]["content"]  # the docs advise the schema in the prompt too


@pytest.mark.parametrize("reply", [
    "not json",
    "{}",
    json.dumps({**FIXTURES[0]["expected"], "casualties": "two"}),
    json.dumps({**FIXTURES[0]["expected"], "items": [{**FIXTURES[0]["expected"]["items"][0], "mode": "more"}]}),
])
def test_bad_reply_raises_extraction_error(reply):
    with pytest.raises(ex.ExtractionError):
        ex.extract("any message", fake_chat(reply))


def test_ollama_chat_sends_schema_temperature_and_model(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, host):
            seen["host"] = host

        def chat(self, **kwargs):
            seen.update(kwargs)
            return type("R", (), {"message": type("M", (), {"content": "{}"})()})()

    monkeypatch.setattr("ollama.Client", FakeClient)
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert ex.ollama_chat([{"role": "user", "content": "hi"}], ex.SCHEMA) == "{}"
    assert seen["host"] == "http://localhost:11434"
    assert seen["model"] == "test-model"
    assert seen["format"] == ex.SCHEMA
    assert seen["think"] is False
    assert seen["options"] == {"temperature": 0, "num_ctx": NUM_CTX}  # another window reloads the shared model

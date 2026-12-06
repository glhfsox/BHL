"""Extraction with a fake model: the fake returns the saved reply for each fixture message. No Ollama needed."""

import json
from pathlib import Path

import pytest

from agent.model import NUM_CTX
from intake import extract as ex
from intake.aliases_stub import ALIASES
from intake.prompt import DEFAULT, Variant
from intake.validate import validate

BASE = Variant()  # the T4b baseline: code maps names to skus, so replies carry no `sku`

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "intake_messages.json").read_text())


def fake_chat(reply: str, calls: list | None = None):
    def chat(messages, schema):
        if calls is not None:
            calls.append((messages, schema))
        return reply

    return chat


@pytest.mark.parametrize("case", FIXTURES, ids=[c["id"] for c in FIXTURES])
def test_fixture_reply_gives_the_labelled_extraction(case):
    """The model writes only the words (`Reply`); validation fills the rest and must arrive at the label."""
    words = {k: case["expected"][k] for k in ex.Reply.model_fields}
    words["items"] = [{k: i[k] for k in ex.ReplyItem.model_fields} for i in words["items"]]
    reply = ex.extract(case["text"], fake_chat(json.dumps(words)), BASE)
    got = validate(case["text"], reply, ALIASES, BASE).extraction.model_dump()
    assert got == {**case["expected"], "sender_quote": case["expected"]["sender"]}


def test_model_sees_only_the_prompt_and_the_message():
    calls = []
    text = FIXTURES[0]["text"]
    ex.extract(text, fake_chat(json.dumps(FIXTURES[0]["expected"]), calls), BASE)
    [(messages, schema)] = calls
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == text
    assert schema == ex.SCHEMA
    assert json.dumps(ex.SCHEMA) in messages[0]["content"]  # the docs advise the schema in the prompt too


def test_default_variant_asks_for_the_sku_with_the_catalog_and_examples():
    calls = []
    reply = {**FIXTURES[0]["expected"], "items": [{**i, "sku": None} for i in FIXTURES[0]["expected"]["items"]]}
    ex.extract("hi", fake_chat(json.dumps(reply), calls), DEFAULT, {"tourniquet": "Tourniquet"})
    [(messages, schema)] = calls
    assert schema == ex.SKU_SCHEMA and json.dumps(schema) not in messages[0]["content"]
    assert "tourniquet: Tourniquet" in messages[0]["content"]
    assert len(messages) == 2 + 2 * DEFAULT.few_shot and messages[-1]["content"] == "hi"


@pytest.mark.parametrize("reply", [
    "not json",
    "{}",
    json.dumps({**FIXTURES[0]["expected"], "casualties_quote": 2}),
    json.dumps({**FIXTURES[0]["expected"], "items": [{**FIXTURES[0]["expected"]["items"][0], "mode": "more"}]}),
])
def test_bad_reply_raises_extraction_error(reply):
    with pytest.raises(ex.ExtractionError):
        ex.extract("any message", fake_chat(reply))


def test_ollama_chat_sends_schema_temperature_and_model(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, host, timeout):
            seen["host"], seen["timeout"] = host, timeout

        def chat(self, **kwargs):
            seen.update(kwargs)
            return type("R", (), {"message": type("M", (), {"content": "{}"})()})()

    monkeypatch.setattr("ollama.Client", FakeClient)
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.setenv("INTAKE_CALL_TIMEOUT_S", "7")
    assert ex.ollama_chat([{"role": "user", "content": "hi"}], ex.SCHEMA) == "{}"
    assert seen["host"] == "http://localhost:11434"
    assert seen["timeout"] == 7.0  # a hung call ends (T8)
    assert seen["model"] == "test-model"
    assert seen["format"] == ex.SCHEMA
    assert seen["think"] is False
    assert seen["options"] == {"temperature": 0, "num_ctx": NUM_CTX}  # another window reloads the shared model

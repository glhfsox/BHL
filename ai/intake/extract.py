"""Extraction: one inbox message → the words of each field, from the local Ollama model.

The model writes only words copied from the message (`Reply`): the time of a call is the time to write its reply
(about 23 tokens a second on the dev Mac, the prompt is cached), so every field that code can read from those words
is left out. The validation step checks the words against the message and fills the rest (`Extraction`).
The schema shapes the reply (Ollama `format`); it does not prove the content.
Manual run against the real model: `uv run python -m intake.extract "<message>"` from ai/. It has no catalog, so it
runs the default prompt with code mapping names to skus; `eval.run_intake` runs the full default with the catalog.
"""

import os
import sys
import time
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ValidationError

from intake import config, prompt

# chat(messages, schema) -> the model's reply text. Tests pass a fake; the default calls Ollama.
Chat = Callable[[list[dict], dict], str]


class Item(BaseModel):
    name: str
    quantity: int | None
    mode: Literal["set", "add"]
    quote: str
    mode_quote: str | None


Direction = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class Extraction(BaseModel):
    """The checked fields of one message (contracts/data/labelled-messages.md), built by `validate`."""

    sender: str | None
    sender_quote: str | None
    location: str | None
    location_quote: str | None
    # How to place `location` on the grid (km from the post, x east, y north); the location step resolves it.
    x_km: float | None
    y_km: float | None
    landmark: str | None
    offset_km: float | None
    direction: Direction | None
    casualties: int | None
    casualties_quote: str | None
    items: list[Item]


class ReplyItem(BaseModel):
    name: str
    quote: str  # the item with its number: the quantity is read from it
    mode: Literal["set", "add"]
    mode_quote: str | None


class Reply(BaseModel):
    """What the model writes. Numbers, grid coordinates and an offset are read from these words in code."""

    sender: str | None
    location: str | None
    landmark: str | None
    casualties_quote: str | None
    items: list[ReplyItem]


class SkuReplyItem(ReplyItem):
    sku: str | None = None  # the catalog sku the model picked, null if no catalog item fits; a reply without it parses


class SkuReply(Reply):
    """The reply shape when the model also picks the sku (prompt variant `sku` = model or both)."""

    items: list[SkuReplyItem]


SCHEMA = Reply.model_json_schema()
SKU_SCHEMA = SkuReply.model_json_schema()
SKU_SCHEMA["$defs"]["SkuReplyItem"]["required"].append("sku")  # Ollama must always write it


class ExtractionError(Exception):
    """The model's reply is not valid JSON for the schema. The message holds the reason, for a retry."""


def ollama_response(messages: list[dict], schema: dict):
    """The whole Ollama reply, with its token counts and timings (the eval reads them)."""
    import ollama

    # No streaming: no byte arrives before the whole reply, so the read timeout bounds the whole call.
    client = ollama.Client(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
                           timeout=config.load().call_timeout_s)
    return client.chat(
        model=os.environ.get("OLLAMA_MODEL", "qwen3:8b"),
        messages=messages,
        format=schema,
        think=False,
        options={"temperature": 0, "num_ctx": 6144},  # as agent/model.NUM_CTX: another window reloads the shared model
    )


def ollama_chat(messages: list[dict], schema: dict) -> str:
    return ollama_response(messages, schema).message.content


def shape(variant: prompt.Variant) -> tuple[type[Reply], dict]:
    """The reply model and its JSON schema: with a `sku` per item when the model picks it."""
    return (Reply, SCHEMA) if variant.sku == "code" else (SkuReply, SKU_SCHEMA)


def extract(text: str, chat: Chat = ollama_chat, variant: prompt.Variant = prompt.DEFAULT,
            catalog: dict[str, str] | None = None) -> Reply:
    model, schema = shape(variant)
    return parse(chat(prompt.messages(text, schema, variant, catalog), schema), model)


def parse(reply: str, model: type[Reply] = Reply) -> Reply:
    try:
        return model.model_validate_json(reply)
    except ValidationError as err:
        raise ExtractionError(str(err)) from err


if __name__ == "__main__":
    start = time.monotonic()
    from dataclasses import replace

    result = extract(" ".join(sys.argv[1:]), variant=replace(prompt.DEFAULT, sku="code"))
    print(result.model_dump_json(indent=2))
    print(f"seconds: {time.monotonic() - start:.1f}", file=sys.stderr)

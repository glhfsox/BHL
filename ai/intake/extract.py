"""Extraction: one inbox message → structured fields with quotes, from the local Ollama model.

The schema shapes the reply (Ollama `format`); it does not prove the content. Checking quotes, numbers and
skus against the message is the validation step's job.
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


class SkuItem(Item):
    sku: str | None = None  # the catalog sku the model picked, null if no catalog item fits; a reply without it parses


class SkuExtraction(Extraction):
    """The reply shape when the model also picks the sku (prompt variant `sku` = model or both)."""

    items: list[SkuItem]


SCHEMA = Extraction.model_json_schema()
SKU_SCHEMA = SkuExtraction.model_json_schema()
SKU_SCHEMA["$defs"]["SkuItem"]["required"].append("sku")  # Ollama must always write it


class ExtractionError(Exception):
    """The model's reply is not valid JSON for the schema. The message holds the reason, for a retry."""


def ollama_chat(messages: list[dict], schema: dict) -> str:
    import ollama

    # No streaming: no byte arrives before the whole reply, so the read timeout bounds the whole call.
    client = ollama.Client(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
                           timeout=config.load().call_timeout_s)
    response = client.chat(
        model=os.environ.get("OLLAMA_MODEL", "qwen3:8b"),
        messages=messages,
        format=schema,
        think=False,
        options={"temperature": 0, "num_ctx": 40960},  # as agent/model.NUM_CTX: another window reloads the shared model
    )
    return response.message.content


def shape(variant: prompt.Variant) -> tuple[type[Extraction], dict]:
    """The reply model and its JSON schema: with a `sku` per item when the model picks it."""
    return (Extraction, SCHEMA) if variant.sku == "code" else (SkuExtraction, SKU_SCHEMA)


def extract(text: str, chat: Chat = ollama_chat, variant: prompt.Variant = prompt.DEFAULT,
            catalog: dict[str, str] | None = None) -> Extraction:
    model, schema = shape(variant)
    return parse(chat(prompt.messages(text, schema, variant, catalog), schema), model)


def parse(reply: str, model: type[Extraction] = Extraction) -> Extraction:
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

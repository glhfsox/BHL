"""One message → a validated draft request: extract, then validate. One model call.

Validation never asks again: what it cannot prove from the message it drops and asks the operator about
(intake/validate.py). Only a reply that is not valid JSON for the schema is retried, with the reply and the error
as two more chat turns; after `RETRIES` such retries the message is `Failed` (the inbox row becomes `failed` for
manual entry). A retry starts only if a whole call still fits before `deadline`. An error from the model call itself
(Ollama down, a timeout) is not caught here: the loop decides (intake/loop.py).
"""

import time
from collections.abc import Callable

from intake import prompt
from intake.extract import Chat, ExtractionError, ollama_chat, parse, shape
from intake.validate import Draft, Failed, validate

RETRIES = 2


def process(text: str, aliases: dict[str, str], chat: Chat = ollama_chat, retries: int = RETRIES,
            variant: prompt.Variant = prompt.DEFAULT, catalog: dict[str, str] | None = None,
            deadline: float | None = None, call_s: float = 0.0,
            clock: Callable[[], float] = time.monotonic) -> Draft | Failed:
    """`catalog` (sku → name) goes into the prompt when the variant lets the model pick the sku.

    `deadline` (on `clock`) ends the retries: a retry starts only if a call of `call_s` seconds ends by then.
    """
    model, schema = shape(variant)
    messages = prompt.messages(text, schema, variant, catalog)
    result = Failed([])
    for attempt in range(retries + 1):
        if attempt and deadline is not None and clock() + call_s > deadline:
            return Failed([*result.errors, "no time left for another try"])
        reply = chat(messages, schema)
        try:
            return validate(text, parse(reply, model), aliases, variant)
        except ExtractionError as err:
            result = Failed([f"the reply does not match the JSON schema: {err}"])
        messages = messages + prompt.retry(reply, result.errors)
    return result

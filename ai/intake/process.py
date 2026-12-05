"""One message → a validated draft request, with retries: extract, validate, and on a model error ask again.

The model's rejected reply and the list of errors go back to it as two more chat turns. After `RETRIES` failed
retries the message is `Failed` (the inbox row becomes `failed` for manual entry). An Ollama connection error is not
caught here: the row stays `pending` and is tried again later (T8).
"""

from intake import prompt
from intake.extract import Chat, ExtractionError, ollama_chat, parse, shape
from intake.validate import Draft, Failed, validate

RETRIES = 2


def process(text: str, aliases: dict[str, str], chat: Chat = ollama_chat, retries: int = RETRIES,
            variant: prompt.Variant = prompt.DEFAULT, catalog: dict[str, str] | None = None) -> Draft | Failed:
    """`catalog` (sku → name) goes into the prompt when the variant lets the model pick the sku."""
    model, schema = shape(variant)
    messages = prompt.messages(text, schema, variant, catalog)
    result = Failed([])
    for _ in range(retries + 1):
        reply = chat(messages, schema)
        try:
            result = validate(text, parse(reply, model), aliases, variant)
        except ExtractionError as err:
            result = Failed([f"the reply does not match the JSON schema: {err}"])
        if isinstance(result, Draft):
            return result
        messages = messages + prompt.retry(reply, result.errors)
    return result

"""The model proposes: one Ollama conversation per attempt, two read-only tools, the operator decides afterwards.

Each call of compose starts a new conversation from a fresh snapshot (prompt.situation): what was rejected reaches
the model through the snapshot, never through an old conversation. The snapshot carries, per request, the flight
code would send (state.fit), so one reply is enough: propose. The model can also call check (state.check); nothing it
does writes to the store. Only the first call of a reply is carried out: a call sent together with check could not
have read its answer. A proposal with a failed check goes back to the model once, with the fit: it may take that, or
propose again, and that one the operator sees as it is.
"""

import asyncio
import os

import httpx

import ollama

from . import prompt, state
from .dispatch import shaped
from .numbers import ModelDown, Unusable

# Per request. Ollama keeps OLLAMA_NUM_PARALLEL such windows in memory (4 × 6144 take 8.6 GB; 4 × 40960 took 30 GB
# and spilled to the CPU), so /next does not wait for intake. The first prompt.FULL requests of the queue take ~245
# tokens each, the rest ~52: about 54 fit.
NUM_CTX = 6144
MAX_REPLIES = 6  # model replies per attempt; each is a tool call or the end
TIMEOUT_S = 120
ROOM = 1536  # tokens left for the replies and check answers after the snapshot; past it Ollama drops the oldest


def composer(client=None):
    """compose(db, round) for dispatch.play. client: an ollama.AsyncClient, or a fake one in tests."""
    client = client or ollama.AsyncClient(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    model = os.environ.get("OLLAMA_MODEL", "qwen3:8b")

    async def compose(db, round) -> dict | None:
        queue = state.queue(db)
        if not queue:
            return None  # nothing to choose from: no need to ask
        history = state.history(db, [r["request_id"] for r in queue])
        drones = state.drones(db)
        fits = state.fits(db, queue, drones)
        snapshot = prompt.situation(queue, drones, state.stock(db), history, round.rejected, round.notes, fits)
        try:
            return await asyncio.wait_for(_talk(client, model, db, snapshot), TIMEOUT_S)
        except TimeoutError as error:
            raise ModelDown(f"no answer within {TIMEOUT_S} s") from error
        except ollama.ResponseError as error:
            if "error parsing tool call" in str(error):  # Ollama could not read the model's call: a bad output
                raise Unusable(f"the tool call could not be read: {str(error)[:200]}") from error
            raise ModelDown(str(error)) from error
        except (ConnectionError, httpx.HTTPError) as error:
            raise ModelDown(str(error) or type(error).__name__) from error

    return compose


async def _talk(client, model: str, db, snapshot: str) -> dict:
    messages = [{"role": "system", "content": prompt.SYSTEM}, {"role": "user", "content": snapshot}]
    last = ""  # the last call and its answer: quoted in the note, so that the next attempt starts elsewhere
    rid, returned = None, False  # the request of the last call; whether a proposal already went back to the model
    for left in reversed(range(MAX_REPLIES)):
        reply = await client.chat(
            model=model,
            messages=messages,
            tools=prompt.TOOLS if left else prompt.TOOLS[-1:],  # the last reply can only be the proposal
            think=False,  # thinking: right answers too, but 116 s instead of 9 s per attempt (qwen3:8b, 05-12)
            options={"num_ctx": NUM_CTX, "temperature": 0},
        )
        if (reply.prompt_eval_count or 0) >= NUM_CTX - ROOM:
            raise ModelDown(f"the queue does not fit the model's window of {NUM_CTX} tokens")
        if not reply.message.tool_calls:
            raise _unusable(f"answered in words instead of calling propose: {(reply.message.content or '')[:200]!r}", rid)
        call = reply.message.tool_calls[0]
        # only the call: qwen3's template drops tool calls from an assistant turn that also has words
        messages.append({"role": "assistant", "tool_calls": [call]})
        name, args = call.function.name, dict(call.function.arguments)
        rid = args["request_id"] if isinstance(args.get("request_id"), str) else rid
        if name == "propose":
            if not left or returned or (answer := _tool(db, "check", args)) == prompt.PASSED:
                return args
            returned = True
            answer += f"\n{_fit(db, args)}Propose the same again to send it anyway."
        else:
            answer = _tool(db, name, args)
        messages.append({"role": "tool", "tool_name": name, "content": answer})
        last = f"; the last {name} was {prompt.line(args)}: {answer}"
    raise _unusable(f"no proposal after {MAX_REPLIES} replies{last}", rid)


def _unusable(text: str, request_id: str | None) -> Unusable:
    error = Unusable(text)
    error.request_id = request_id
    return error


def _fit(db, args: dict) -> str:
    """What code would send with the request and drone of a failed proposal, when it names real ones."""
    try:
        return f"The fit is {prompt.fit_text(state.fit(db, shaped(args)['request_id'], args['drone_id']))}\nPropose that. "
    except Unusable:
        return ""


def _tool(db, name: str, args: dict) -> str:
    if name != "check":
        return f"there is no tool {name!r}: call check or propose"
    try:
        return prompt.check_text(state.check(db, shaped(args)))
    except Unusable as error:  # an id that does not exist, a bad load: the model reads why and tries again
        return f"cannot check: {error}"

"""The operator's commands for a UI, without the IDE (#71; contracts/ai/events.md, "From a UI").

    python -m agent.cli next                     one round. Each proposal is a `proposal_made` event with the card text;
                                                 the UI decides it with `python -m store decide`, and this process goes
                                                 on from that decision, as the IDE round does after a click
    python -m agent.cli outcome|release|drone …  the same as /outcome, /release and /drone in the IDE chat

Run from ai/ with data/store on PYTHONPATH (run-cli.sh does both). It prints what the IDE chat would say.
"""

import asyncio
import os
import sys

import store

from . import dispatch, model

WAIT_MINUTES = 30  # a card nobody decides: the round is cancelled and the process ends
COMMANDS = {"outcome": dispatch.outcome, "release": dispatch.release, "drone": dispatch.drone}


async def next_round(db) -> None:
    if waiting := store.open_proposals(db):  # from either side: the model would only propose the same flight again
        print(f"Proposal {waiting[-1]['id']} is open: decide it first.")
        return

    async def ask(title: str):  # nobody clicks here: the decision comes through the store
        await asyncio.sleep(WAIT_MINUTES * 60)
        return None, None

    async def say(text: str) -> None:
        print(text + "\n", flush=True)

    path = os.environ.get("DISPATCH_SCRIPT")  # a JSON file of proposals instead of the model, for tests
    await dispatch.next_round(db, dispatch.scripted(path) if path else model.composer(), ask, say, via="ui")


def main(argv: list[str]) -> int:
    command, arg = (argv[0] if argv else ""), " ".join(argv[1:])
    if command != "next" and command not in COMMANDS:
        print(__doc__)
        return 2
    db = store.connect()
    try:
        for note in dispatch.hold_for_losses(db).values():  # the loss limit holds without the IDE too
            print(note)
        if command == "next":
            asyncio.run(next_round(db))
        else:
            print(COMMANDS[command](db, arg))
    except store.Refused as refusal:
        print(f"Refused by the store: {refusal}.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

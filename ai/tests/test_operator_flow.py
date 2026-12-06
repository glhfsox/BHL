"""The operator's whole session through ACP, as the IDE plays it: the walk-through that used to be done by hand.

Proposals come from a file (DISPATCH_SCRIPT), so this needs no model; tests/test_model.py covers the model loop and
eval/ runs the real one.
"""

from storekit import proposal
from test_acp_smoke import Operator, ready, talk

D1, D2, D3 = (proposal(drone=d, tourniquet=2) for d in ("D-1", "D-2", "D-3"))


def test_a_whole_session(tmp_path) -> None:
    operator = Operator("drone_unavailable", "skip", "other", "hold", None, "approve", "approve", "approve", "approve")
    prompts = [
        "hello",  # the command list
        "/next",  # D-1 drone unavailable, D-2 skip, D-3 other reason…
        "/outcome",  # refused: the round waits for the reason
        "wind",  # third rejection: the round is over
        "/drone D-1 ready",
        "/next",  # D-1 hold, then the dialog of D-2 is closed
        "/release R-1",
        "/next",  # D-1 approved
        "/outcome",
        "/outcome F-1 delivered",
        "/next",  # R-1 is closed: the store refuses all three, the file runs out
        "/cancel",
    ]
    stops = talk(operator, ready(tmp_path), *prompts, proposals=[D1, D2, D3])
    said = "\n".join(operator.said)
    assert stops[5] == "cancelled" and stops.count("cancelled") == 1
    assert operator.said[0].startswith("Commands:\n/next")
    for text in (
        "attempt 1 of 3",
        "attempt 3 of 3",
        "Why not? Type the reason, or /cancel to drop the round.",
        "This round waits for your reason: type it, or /cancel.",
        "Three proposals rejected, nothing is planned.",
        "D-1 is now ready.",
        "request FAILED (held)",
        "Round cancelled.",
        "R-1 is back in the queue.",
        "Approved: flight F-1 created.",
        "F-1  approved  R-1  D-1",
        "F-1 reported delivered by the operator. Request R-1 is closed; drone D-1 is ready.",
        "The store refused this flight (request_not_open: closed). It costs no attempt.",
        "Nothing to propose.",
        "No round is waiting.",
    ):
        assert text in said, text
    assert operator.choices == []  # every planned answer was asked for

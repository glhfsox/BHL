"""One /next round: the model proposes, the operator decides, three attempts at most. No I/O here."""

import json
from dataclasses import dataclass, field
from enum import Enum

MAX_ATTEMPTS = 3
MAX_STRIKES = 2  # bad outputs from the model in a row (a repeat of a rejected proposal, or no proposal at all)
TAGS = ("skip", "drone_unavailable", "hold", "other")


class State(str, Enum):
    COMPOSING = "composing"  # the model is working on a proposal
    AWAITING_DECISION = "awaiting_decision"  # the card is shown, the permission dialog is open
    AWAITING_REASON = "awaiting_reason"  # the operator chose "other reason"; their next message is the reason
    APPROVED = "approved"
    EXHAUSTED = "exhausted"  # MAX_ATTEMPTS proposals rejected
    FAILED = "failed"  # the model gave MAX_STRIKES bad outputs in a row, or could not be asked at all
    CANCELLED = "cancelled"
    NOTHING = "nothing_to_propose"


ENDED = {State.APPROVED, State.EXHAUSTED, State.FAILED, State.CANCELLED, State.NOTHING}


def proposal_key(proposal: dict) -> str:
    """Two proposals are the same when request, drone, spool type and load match; item order does not count."""
    return json.dumps(
        [proposal["request_id"], proposal["drone_id"], proposal["spool_type_id"], sorted(proposal["items"].items())]
    )


@dataclass
class Round:
    id: str
    state: State = State.COMPOSING
    attempt: int = 1
    proposal: dict | None = None
    rejected: list[dict] = field(default_factory=list)  # {"attempt", "proposal", "tag", "text"}: shown to the model
    notes: list[str] = field(default_factory=list)  # what else the model must hear before it tries again
    refusals: list[str] = field(default_factory=list)  # keys of proposals the store refused at approval
    strikes: int = 0
    stuck: str | None = None  # the request the model last failed on, when it said one: the operator can /hold it

    @property
    def ended(self) -> bool:
        return self.state in ENDED

    def _expect(self, state: State) -> None:
        if self.state is not state:
            raise ValueError(f"round {self.id} is {self.state.value}, expected {state.value}")

    def _strike(self, note: str) -> None:
        self.notes.append(note)
        self.strikes += 1
        if self.strikes >= MAX_STRIKES:
            self.state = State.FAILED

    def propose(self, proposal: dict) -> bool:
        """The model's proposal. False when it repeats one rejected in this round: do not show it, ask again."""
        self._expect(State.COMPOSING)
        key = proposal_key(proposal)
        for old in self.rejected:
            if proposal_key(old["proposal"]) == key:
                self._strike(f"Already rejected in this round ({old['tag']}: {old['text'] or 'no comment'}).")
                return False
        if key in self.refusals:  # without this a model that repeats itself would loop: a refusal costs no attempt
            self._strike("The store already refused this exact proposal in this round.")
            return False
        self.proposal, self.strikes, self.state = proposal, 0, State.AWAITING_DECISION
        return True

    def model_failed(self, why: str, request_id: str | None = None) -> None:
        self._expect(State.COMPOSING)
        self.stuck = request_id
        self._strike(why)

    def broken(self, note: str) -> None:
        """The model could not be asked (Ollama down, too slow): nothing to retry within this round."""
        self._expect(State.COMPOSING)
        self.notes.append(note)
        self.state = State.FAILED

    def nothing(self) -> None:
        self._expect(State.COMPOSING)
        self.state = State.NOTHING

    def approve(self) -> None:
        self._expect(State.AWAITING_DECISION)
        self.state = State.APPROVED

    def refused(self, reason: str, remember: bool = True) -> None:
        """The store refused the approved flight (the state changed meanwhile): same attempt, the model tries again.

        remember=False when the request itself changed since the card (answered, reopened): the same flight may pass now.
        """
        self._expect(State.AWAITING_DECISION)
        self.notes.append(reason)
        if remember:
            self.refusals.append(proposal_key(self.proposal))
        self.proposal, self.state = None, State.COMPOSING

    def reject(self, tag: str) -> None:
        self._expect(State.AWAITING_DECISION)
        if tag not in TAGS:
            raise ValueError(f"unknown rejection tag {tag!r}")
        if tag == "other":
            self.state = State.AWAITING_REASON
        else:
            self._rejected(tag, "")

    def reason(self, text: str) -> None:
        self._expect(State.AWAITING_REASON)
        self._rejected("other", text)

    def _rejected(self, tag: str, text: str) -> None:
        self.rejected.append({"attempt": self.attempt, "proposal": self.proposal, "tag": tag, "text": text})
        self.proposal = None
        if self.attempt >= MAX_ATTEMPTS:
            self.state = State.EXHAUSTED
        else:
            self.attempt, self.state = self.attempt + 1, State.COMPOSING

    def reason_dropped(self) -> None:
        """The proposal was decided on the other side while the operator typed a reason: the round follows that."""
        self._expect(State.AWAITING_REASON)
        self.state = State.AWAITING_DECISION

    def cancel(self) -> None:
        if not self.ended:
            self.state = State.CANCELLED

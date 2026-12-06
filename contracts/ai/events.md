# Contract: events the dispatch agent writes — DRAFT

> **Status: draft.** Owner: glhfsox (`ai/agent/`). Event names and the keys below are stable; keys may be added.
> The table, the hash chain and how to read events: [contracts/data/store.md](../data/store.md) (`events`, `store.events_after`).

One `/next` of the operator is a **round**: up to three proposals, each approved or rejected by the operator. Every step is a row in `events`; rows of one round share `payload.round_id`. Nothing here changes a store table by itself: flights, holds and drone statuses change only through the store's functions, which write their own events (`proposal_approved`, `request_held`, `drone_unavailable`, `flight_report`, …). The operator's decision on a proposal is written by `store.decide`, whichever side made it: the IDE chat or a UI (see "From a UI").

| Event | When | `request_id` column | Payload |
|---|---|---|---|
| `round_started` | the operator asked for a round: `/next` in the IDE chat, or `agent.cli next` from a UI | — | `{round_id, via}` |
| `proposal_made` | a proposal was shown to the operator as a card. The event's `id` is the proposal's id | the proposed request | `{round_id, attempt, proposal, score, distance_km, cargo_kg, checks, card}` |
| `proposal_approved` | written by `store.decide` (through `store.approve_flight` or `store.split_and_approve`, see below) when the operator approved | the request (and `flight_id`) | the store's `{drone_id, spool_type_id, items}` plus ours: `{round_id, attempt, score, distance_km, cargo_kg, checks, via, edited}`, and `original` (the proposal's drone, spool and items) when the operator edited the flight before approving (#85) |
| `proposal_refused` | written by `store.decide`: the operator approved, but the store refused the flight (the state changed while the card was open); costs no attempt | the proposed request | as `proposal_made` without `card`, plus `{via, refusal, detail}`: the store's reason tag and its text, e.g. `drone_not_ready`, `D-1 is in_flight`; and `changes` when the operator had edited the flight (#85) |
| `proposal_rejected` | written by `store.decide`: the operator rejected the proposal | the proposed request | `{round_id, attempt, proposal, reason_tag, reason_text, via}` |
| `round_ended` | the round is over | — | `{round_id, state}` |
| `skip_cleared` | `/release` of a request that is not held but skipped: the skip no longer hides it | the request | `{}` |

- `via`: the side the operator used, `ide` (the IDE chat) or `ui` (a UI, see "From a UI"). On `round_started` it is the side that asked for the round; on a decision, the side that decided. Events written before #71 have no `via`: read that as `ide`.
- `card`: the text of the card exactly as the IDE chat shows it (stock left after the flight, the place in the queue, `Unclear:` and `Changed:` lines included), so a UI can show the operator the same thing.
- **A proposal is open while its `proposal_made` is the newest event of its round** (of its `payload.round_id`). The next event of that round closes it: `proposal_approved`, `proposal_rejected`, `proposal_refused` or `round_ended`. After a refusal the agent proposes again with the same `attempt`, so `round_id` + `attempt` does not name one proposal; the event id does. Only an open proposal can be decided: `store.decide` refuses the rest with `already_decided`.
- `attempt`: 1, 2 or 3 inside the round.
- `proposal`: `{request_id, drone_id, spool_type_id, items: {sku: quantity}}`.
- `score`: `{total, terms: [{term, points, kb_ref, amount?}]}`, the urgency of the request at that moment; `null` when nothing of the request was still needed.
- `checks`: seven rows, always in this order: `weight`, `battery`, `fiber` (`{check, ok, used, limit, unit, kb_ref}`), `stock` (`short: {sku or spool type: on hand}`), `need` (`over: {sku: still needed}`), `drone` (`status`), `request` (`state`, `held`; ok when not held and `open`, `in_progress`, or `needs_clarification` with at least one unclear item). A failed check (`ok: false`) does not block the proposal: the operator sees it and decides. The store refuses on stock, need, drone and request; it does **not** check weight, battery or fiber, so a flight may exist whose `proposal_approved` holds a failed check.
- Approving the clear part of a `needs_clarification` request (#40; the card said `(clear part)`): the agent calls `store.split_and_approve`, which writes in one transaction `request_created` for the new request (`R-12.1`, with the unclear items), `request_split` on the original (`{new_request_id, moved_skus}`), then `proposal_approved` as above; the original becomes `open`. The agent goes by the state the card showed: if the request was answered while the card was open, the store refuses (`not_needs_clarification`), none of the three is written, and the agent writes `proposal_refused`.
- `reason_tag`: `skip` (the request is hidden from the agent's queue for 10 minutes or until a later `request_updated`, `request_released` or `skip_cleared`), `drone_unavailable` (followed by the store's `drone_unavailable` event), `hold` (followed by `request_held`), `other` (`reason_text` holds the operator's words and is required; the IDE leaves it empty for the other tags, a UI may send words with any tag). The rejection is written first; when the store then refuses the hold or the status change, the rejection stays and no store event follows.
- `state` of `round_ended`: `approved`, `exhausted` (three rejections), `nothing_to_propose`, `failed` (two unusable proposals in a row, or the model could not be asked: Ollama down or not answering within 120 s, or the queue too big for its window), `cancelled`. A `round_started` without a `round_ended` means the agent stopped mid-round.

The agent also holds requests through the store: on every operator command, each request that is not closed and whose place (the same `x_km`, `y_km`) has reached the knowledge base's `loss_limit` of lost flights gets `request_held` with `reason` `agent: <n> flights lost to this place`, unless a `request_released` for it came after the last loss there. `/release` is the operator's explicit retry; a further loss holds it again.

The operator's commands write store events, and one of ours: `/outcome F-7 lost fiber_break` → `flight_report` (source `operator`), `/hold R-12` → `request_held` (reason `operator: hold`), `/release R-12` → `request_released` when it is held, else `skip_cleared` when it is skipped (neither: nothing is written), `/drone D-3 ready` → `drone_ready` / `drone_unavailable`.

## From a UI (#71)

The operator can decide the same proposals in the IDE chat and in a UI. Both sides write a decision with the same call, `store.decide`, so the events are the same and a proposal is decided once.

- **Read** the open proposals (the rule above) and show `payload.card`, or draw your own card from `proposal`, `score` and `checks`:
  ```sql
  SELECT e.id, e.request_id, e.at, e.payload FROM events e
   WHERE e.type = 'proposal_made' AND NOT EXISTS (
     SELECT 1 FROM events n WHERE n.id > e.id
        AND json_extract(n.payload, '$.round_id') = json_extract(e.payload, '$.round_id'))
   ORDER BY e.id;
  ```
- **Decide** with `python -m store decide` ([contracts/data/store.md](../data/store.md#decide-a-proposal-from-a-ui)): the proposal's id, `approve` or a `reason_tag`, and the operator's words; with `approve`, optional `changes` (`drone_id`, `spool_type_id`, `items`) approve an edited flight (#85). The flight and its numbers come from the `proposal_made` event, never from the caller. A card the other side has decided is refused with `already_decided`; watch `events` to take it off the screen before the click.
- **Start a round without the IDE**: `ai/run-cli.sh next` (needs Ollama, not the IDE). Start it in the background: the process lives for the whole round. It writes `proposal_made`, waits for the decision to appear in `events`, then goes on exactly as the IDE round does: a rejection brings the next proposal 10–120 s later (three at most), an approval ends the round. A card nobody decides for 30 minutes ends the round as `cancelled`. While any proposal is open, from either side, it asks no model: it prints `Proposal 412 is open: decide it first.` and exits. If the process dies, its open proposal can still be decided, but no further proposal and no `round_ended` follow. The same holds for an IDE round that stopped with a card open (the session was closed, or the operator never typed the reason after "Other reason…"): the card stays open, and `run-cli.sh next` asks no model until someone decides it, so a UI should show every open proposal, whichever side started its round.
- **The other commands**: `ai/run-cli.sh outcome F-7 lost fiber_break`, `ai/run-cli.sh release R-12`, `ai/run-cli.sh drone D-3 ready` do what `/outcome`, `/release` and `/drone` do and print the same reply; exit code 1 when the store refused. Their store events (`flight_report`, `request_released`, `drone_ready`, …) carry no `via`.
- **What the IDE operator sees**: when a UI decides a card that is open in the IDE chat, the agent withdraws the dialog within a second, writes `Decided in the UI: rejected (skip).` and goes on with the round. The agent's rules apply to both sides: the loss-limit hold runs on every `run-cli.sh` command as on every IDE command, and a `skip` hides the request for 10 minutes whoever chose it.

## Example: one round, first proposal rejected in the IDE, second approved in a UI

```json
{"type": "round_started", "payload": {"round_id": "1b8e4fb3", "via": "ide"}}

{"type": "proposal_made", "request_id": "R-1", "payload": {
  "round_id": "1b8e4fb3", "attempt": 1,
  "proposal": {"request_id": "R-1", "drone_id": "D-1", "spool_type_id": "spool-10km", "items": {"tourniquet": 6, "water_l": 1}},
  "score": {"total": 127.0, "terms": [
    {"term": "life_saving", "points": 100.0, "kb_ref": "kb/triage.md#urgency-levels"},
    {"term": "casualties", "amount": 2, "points": 20.0, "kb_ref": "kb/triage.md#casualties"},
    {"term": "waiting_min", "amount": 14, "points": 7.0, "kb_ref": "kb/triage.md#waiting"}]},
  "distance_km": 7.406, "cargo_kg": 1.48,
  "checks": [
    {"check": "weight", "ok": true, "used": 2.38, "limit": 3.0, "unit": "kg", "kb_ref": "kb/fleet.md#drone-types"},
    {"check": "battery", "ok": true, "used": 14.812, "limit": 19.2, "unit": "km", "kb_ref": "kb/fleet.md#drone-types"},
    {"check": "fiber", "ok": true, "used": 8.887, "limit": 10.0, "unit": "km", "kb_ref": "kb/fleet.md#spool-types"},
    {"check": "stock", "ok": true, "short": {}},
    {"check": "need", "ok": true, "over": {}},
    {"check": "drone", "ok": true, "status": "ready"},
    {"check": "request", "ok": true, "state": "open", "held": false}],
  "card": "```\nNEXT DELIVERY   request R-1 → Birch-2        attempt 1 of 3 · queue place 1 of 1\n…\n```"}}

{"type": "proposal_rejected", "request_id": "R-1", "payload": {
  "round_id": "1b8e4fb3", "attempt": 1,
  "proposal": {"request_id": "R-1", "drone_id": "D-1", "spool_type_id": "spool-10km", "items": {"tourniquet": 6, "water_l": 1}},
  "reason_tag": "drone_unavailable", "reason_text": "", "via": "ide"}}

{"type": "drone_unavailable", "payload": {"drone_id": "D-1", "reason": "operator: unavailable"}}

{"type": "proposal_made", "request_id": "R-1", "payload": {"round_id": "1b8e4fb3", "attempt": 2, "proposal": {"request_id": "R-1", "drone_id": "D-2", "...": "..."}, "...": "..."}}

{"type": "proposal_approved", "request_id": "R-1", "flight_id": "F-1", "payload": {
  "round_id": "1b8e4fb3", "attempt": 2, "via": "ui", "drone_id": "D-2", "spool_type_id": "spool-10km", "items": {"tourniquet": 6, "water_l": 1},
  "score": {"...": "as in proposal_made"}, "distance_km": 7.406, "cargo_kg": 1.48, "checks": ["as in proposal_made"]}}

{"type": "round_ended", "payload": {"round_id": "1b8e4fb3", "state": "approved"}}
```

## Reading

```sql
-- why a flight was sent: the numbers the operator saw
SELECT payload FROM events WHERE type = 'proposal_approved' AND flight_id = 'F-1';
-- what was rejected for a request, and why
SELECT payload FROM events WHERE type = 'proposal_rejected' AND request_id = 'R-1';
```

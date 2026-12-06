# Operator console (spdsslg) — design brief

ELEOS, the project's operator UI. It started as a second UI next to the first `frontend/` dashboard (SviatoslavShpylovyi, since removed) so the two could be compared. Designs were started in Stitch (`prompts.md`); the clickable prototype is https://claude.ai/artifact/2jtwAqjiyCLNDdbGFXYyR1. The app is plain **React** (web) in `frontend/`; Stitch and the prototype are visual references. Keep it uncluttered: show only what the operator acts on.

## Look

Same design language as the first dashboard had, so the two compared on layout and logic, not on paint: light, grayscale only (`frontend/src/styles.css`), Alliance No.1/No.2 (Inter as stand-in), 4 px radius, black nav rail, request state by glyph SHAPE (open ● circle, in progress ◆ diamond, needs clarification ▲ triangle, closed □ hollow square), attention dot, HELD tag, count pill for a shared spot, post square, landmark diamond.

## Navigation

| Tab | What it is |
|---|---|
| **Map** (default) | One scrolling page. Top: the map with the details panel on the **right** when a request is selected (the map pans so the chosen dot stays visible), a line of requests without a location, and a short legend. Below: the full **priority queue**, every request ordered by the knowledge-base score (the score itself is not shown); requests without a place are in it as "no place yet". Below the queue: **messages** (received, waiting for intake, failed, ended in a question, and the list with Recover for failed ones). No separate statistics tab. |

## Business rules the UI must follow

Sources: OVERVIEW.md §4, §7 (B1, B2, S3, A5, A7), `contracts/data/*.md`.

**Data and refresh**
- Reads the shared SQLite file (`BHL_DB_PATH`) read-only; a change shows within 5 s (B1). If the file cannot be read, keep the last good data and mark it stale.
- Loads nothing from the internet, map included (B2): the map is a drawn grid, no tiles, bundled fonts.
- Decisions (ask for proposals, approve, reject with a reason, hold, release, report an outcome, set a drone's status, split + approve) can be made **both in the IDE chat and in this UI** (#71). Every decision goes through the dispatch agent's code path, so its events are the same whichever side decided, plus `via: ide | ui`. A card decided on one side shows as decided on the other. How the UI sends decisions is open until #71 is settled. Until then the UI is read-only apart from recovering a failed inbox message (#55, `python -m store recover-inbox`).
- Times are UTC, 24 h.

**Priority queue**
- Order = the knowledge-base score (not displayed), recomputed from `kb_params` and `urgency_levels`: urgency points of the most urgent item still needed (unclear items count too) + `casualty_points` per wounded up to `casualty_cap` + `waiting_points_per_min` from the first message up to `waiting_cap`; equal scores → first received.

**Map**
- No terrain: a plain km grid. Terrain we don't know would only suggest places that aren't real; landmarks are the only geography, as labels.
- The map can be dragged and zoomed; selecting a request centres it.
- Local grid in km, x east, y north; our post is the centre, at `kb_params.post_x_km/post_y_km` (0, 0 today). Never a hard-coded grid.
- Reach rings, each labelled with what it means: the farthest a drone can deliver with each spool, fiber reach = `spool_types.length_km / slack_factor` (5 km spool → 4.2 km, 10 km spool → 8.3 km). The battery reach (`range_km × (1 − battery_reserve) / 2` = 9.6 km) is beyond the longest spool, so it limits nothing today and is not drawn.
- Landmarks from the store (`landmarks`): tree line (4.2, 6.1), water tower (−2.0, 3.5).
- A glyph per request with a place, labelled with its id only: shape = state (`v_request_state`); a black dot on it = a flight overdue or lost. Rank and waiting are in the queue and the details, not on the map.
- Requests without a place are never hidden: they head the request list (with "Where are you?" and the raw message), are counted in the header, and open the same details panel.
- Flights: a solid line post → destination while in the air, dashed when overdue. Lost flights show on the request (dot) and in its details, not as lines. No live drone positions exist in the store.
- Legend: one short list, only what is drawn (four states, the attention dot, flight line, reach ring).

**Decisions in the UI (after #71)**
- A proposal card: request, drone, spool, cargo, distance, and the seven checks. A failed check is shown but does not block the decision. Buttons: Approve; Reject with a reason (skip, drone unavailable, hold, other + text).
- On a request: Release (held or skipped), and Split + approve for needs clarification (#40). On a flight: report an outcome (delivered, lost + cause, returned). On a drone: ready or unavailable.
- If the store refuses (the state changed meanwhile), show the store's reason on the card.

**Request details (right panel)** — layout as in the `frontend/` dashboard: "Details" title; id / sender, state, received time and place; agent proposal (Approve / Reject…) when there is one; Delivery status (still needed, in flight, one card per flight with "View report"); collapsed "Radio message" and "Extracted fields"; Supplies table; collapsed History.
- Header: id, sender, state, held (with reason; `agent: …` means the loss-limit hold, A5), split from (#40), waiting time since the first message (not reset by clarification or split).
- Place: as said, coordinates, source (`message`, `landmark`, `last_place`, `operator`).
- Items from `v_item_needs`: requested, delivered, in flight, still needed (do not recompute). Items waiting for a quantity (`request_unclear_items`) with their question.
- Evidence: every message that fed the request (`request_messages`), each extracted field with its exact quote.
- Flights: drone, spool, cargo, status, outcome and cause (`returned` is not delivered), losses to this place vs `loss_limit` (2).
- Audit trail: events with time, source, summary and hash chain (S3); score terms cite `kb_ref` + `kb_version`.

**Messages (under the queue)**
- Inbox: pending (intake backlog; at ~18 s per message it grows when messages come faster), done, failed with error; recovery of failed ones.
- Shift summary (A7): requests open/closed, flights delivered/lost/returned, stock used and lost by cause, spools on hand, drones ready/in flight/lost/maintenance.

## Stitch prompts

The prompts used are kept in this folder (`prompts.md`) so the designs can be regenerated.

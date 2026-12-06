# Demo capture: a staged exercise for ELEOS footage

A repeatable exercise for screenshots and video of ELEOS (`frontend/`) without a model server. `director.py` stages two things the model would do:

- **Intake:** a radio message becomes a request. `msg` writes the message to `inbox`, waits `INTAKE_DELAY` (default 4 s), then saves the request through `store.save_request`, linked to that message, exactly as intake does.
- **The dispatch agent's choice:** which request, drone, spool and load it proposes. `plan` writes the proposals to `dispatch.json`, which `ai/run-cli.sh next` reads through its `DISPATCH_SCRIPT` test hook instead of asking Qwen.

Everything else is the real system: the agent's round, card, score and all seven checks; the store and its events; the operator's decisions and edits in ELEOS; the simulator's flights and reports.

Staged proposals on screen look like the model's. Caption the footage **Simulated exercise**, as [demo-script.md](../demo-script.md) asks.

## Setup

From the repo root, in Git Bash. The demo store is `data/var/demo.db`, never the shared `bhl.db`.

```bash
export BHL_DB_PATH="$PWD/data/var/demo.db"         # absolute: the simulator and run-cli.sh run from their own folders

python presentation/capture/director.py init        # stop ELEOS and the simulator first: they keep the file open

# two more terminals, same BHL_DB_PATH
(cd frontend && npm run dev)                          # ELEOS on http://localhost:5174
(cd data/simulator && python -m sim sqlite --seed 3 --speed 15 --echo)   # 15× real time: flights take 12–35 s
```

During the recording, a third terminal drives the story (commands in [The case](#the-case)):

```bash
python presentation/capture/director.py msg willow                         # a radio message arrives
python presentation/capture/director.py plan pine willow                   # the next round's proposals, in order
DISPATCH_SCRIPT="$PWD/data/var/dispatch.json" ai/run-cli.sh next           # the round; it lives until a proposal is approved
```

To start over: stop ELEOS and the simulator, run `init`, then start them again.

## The case

### Starting state (`init`)

KB and fleet from `data/store/seed/demo.json`: drones D-1 to D-4 (3 kg, 19.2 km battery), 5 km and 10 km spools, post at (0, 0). Four messages arrived 6 to 14 minutes earlier and are already requests:

| Request | Radio message | Kind | Read as |
|---|---|---|---|
| R-1 Alder-8 | "Alder-8, grid 1.8 2.4, two wounded, need four tourniquets and six bandages, over" | clear | open; 4 tourniquets, 6 bandages; 2 wounded; place from the grid |
| R-2 Pine-1 | "...Pine-1 ... at the water tower ... [static] ... three litres of water, how copy" | noisy | open; 3 L water; place from the landmark (water tower, -2.0, 3.5) |
| R-3 Oak-7 | "Oak-7 here, grid 5.2 -1.0, requesting two boxes of five-five-six, over" | clear | open; 2 boxes 5.56 |
| R-4 Birch-2 | "Birch-2, need a couple of bandages and some water, over" | incomplete | **needs clarification**: no place; 2 bandages; water without a quantity ("How much water is needed?") |

### Live messages (`msg`)

| Command | Radio message | Becomes |
|---|---|---|
| `msg willow` | "Willow-6, one km north of the tree line, three wounded, need six tourniquets, urgent, over" | R-5: 6 tourniquets, 3 wounded, at (4.2, 7.1), 8.2 km out: **rank 1** |
| `msg maple` | "This is Maple-5, grid -3.0 -2.5, four litres of water when you can, over" | R-6: 4 L water |

### Rounds and the operator's actions

| Round | `plan` | Agent proposes | Operator does in ELEOS | Result |
|---|---|---|---|---|
| 1 | `plan pine willow` | R-2: D-1, 5 km spool, 2 L water (rank 4) | **Reject…** → Other → "Willow-6 has three wounded: tourniquets first" → Confirm reject | `proposal_rejected` (other); attempt 2 follows at once |
| 1, attempt 2 | (same file) | R-5: D-1, **10 km spool**, 6 tourniquets; fiber 9.9 of 10 km | **Approve** | F-1 flies 8.2 km; delivered; R-5 closed |
| 2 | `plan alder` | R-1: D-2, 5 km spool, 4 tourniquets + 6 bandages | **Edit, then approve**: drone → D-3, bandages → 4 → **Approve edited** | F-2 with D-3; `proposal_approved` has `edited` and `original`; after delivery R-1 stays **open**, 2 bandages still needed |
| — | — | — | R-4 (chip "R-4 Birch-2" under the map): **Edit request** → + Add item: water 2 → x -1.5, y -3 → note, reason → **Save changes** | `request_updated` (source operator); R-4 becomes open and appears on the map |
| 3 | `plan birch` | R-4: D-4, 5 km spool, 2 bandages + 2 L water | **Approve** | F-3 flies and is delivered |

Every staged proposal passes all seven checks on this fleet. In round 1 the agent proposes R-2 although R-5 ranks first: that's what gives the operator a reason to reject. R-3 and R-6 stay open throughout, as background.

### Expected end state

| Request | State | Still needed | Flight |
|---|---|---|---|
| R-1 Alder-8 | open | 2 bandages | F-2 delivered (D-3, edited) |
| R-2 Pine-1 | open | 3 L water | none; one rejected proposal |
| R-3 Oak-7 | open | 2 boxes 5.56 | none |
| R-4 Birch-2 | closed | — | F-3 delivered |
| R-5 Willow-6 | closed | — | F-1 delivered |
| R-6 Maple-5 | open | 4 L water | none |

The simulator picks outcomes at random. With `--seed 3` all three flights were delivered; another seed can lose one, and the request then goes back to waiting.

## What to capture

Browser at 1920×1180, 100 % zoom, Chrome. Keep 2–3 s of still footage at both ends of each scene. Move the cursor slowly and pause on what the voice-over names. A single take of all scenes runs about 3 minutes; cut it down in the edit.

| # | Scene | Action | Hold on (acceptance frame) |
|---|---|---|---|
| 1 | The map is live | Wheel-zoom in on the map, drag to pan, click pins R-2, R-3, R-1 (details follow), zoom out, **Re-centre**, close details | A selected pin with its details: state, place, rank |
| 2 | Messages arrive | Scroll to **Messages**; run `msg willow`, then `msg maple` | The new rows with "Request R-5" / "R-6"; R-5 at the top of the queue |
| 3 | Evidence | Select R-5; open **Radio message** and **Extracted fields** | The quote next to each value: "6 from 'six tourniquets'", the place "1 km north of the tree line · 4.2 E, 7.1 N" |
| 4 | Reject | `plan pine willow`, start the round; click pin R-2; **Reject…**, Other, type the reason, **Confirm reject** | The card's seven ✓ checks; the reason in the reject form |
| 5 | The next proposal | Click pin R-5; the attempt 2 card; **Approve** | Spool 10 km, fiber 9.899 / 10 km ✓; then the flight line from Post to R-5 and "F-1 in flight" |
| 6 | Edit, then approve | `plan alder`, start the round; click pin R-1; **Edit, then approve**; Drone D-3; Pressure bandage 4; **Approve edited** | The edit form with the changed drone and quantity; then "F-2 in flight" |
| 7 | Clarification | Click "R-4 Birch-2" under the map; **Edit request**; add water 2, x -1.5, y -3, note, reason; **Save changes** | "Asked: How much water is needed?"; the filled form; R-4 appearing on the map |
| 8 | Third round | `plan birch`, start the round; click pin R-4; **Approve** | Three flights on the map |
| 9 | Outcome | After F-2 lands: click pin R-1, **View report** | "Delivered · Reported by the simulator"; history: operator approved F-2 with 4 pressure bandages, 4 tourniquets (via UI), took off, delivered; R-1 still needs 2 bandages |

Stills worth keeping: overview, zoomed map with a selection, messages arrived, evidence, reject form, approved card (10 km), edit form, clarification form, three flights, flight report.

## Known gaps on screen

- The **Messages** header counts ("142 received, 6 waiting, 3 failed, 7 ended in a question") are fixed numbers in the console, not the store's. Crop them out or keep them out of focus.
- The header reads "Live · store": true of the data, but nothing on screen says the proposals were staged. Caption it.
- The place note typed in scene 7 becomes the place shown in the queue, so type the grid ("grid -1.5 -3.0") rather than a sentence.

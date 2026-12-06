# Overview

One file for the whole team: what we build, what the task demands, how the system is split, who owns what, and when it counts as done. Rules for agents and git are in [AGENTS.md](AGENTS.md).

## 1. What we build

An offline agent for a command post. It decides which resupply request to serve first when requests arrive faster than drones can fly.

Units ask for supplies over the radio. A local language model turns each message into a structured request. Tools written in plain code score urgency and check what a fiber-optic drone can really carry and reach. The model reads the state through these tools and composes one delivery with its reasons, a human approves or rejects it in the IDE chat or in the ELEOS console, and the flight result updates the state. Every step is logged.

Fiber drones cannot be jammed, but each flight uses up a spool of fixed length, and a longer spool is heavier. That is the physical budget every proposal must respect.

### Life of one request

1. **Heard:** a text message arrives in the inbox (voice comes later).
2. **Understood:** the model turns it into a request. If it cannot, it asks and does not guess.
3. **Rated:** a tool sets the urgency and names the rule it used.
4. **Planned:** the model picks the request and the drone; code gives it the spool and the load that fits (the most urgent items first) with the weight, battery and fiber checks. If not everything fits, it proposes a part.
5. **Approved or rejected:** the operator decides in the IDE chat or in ELEOS. A rejection goes back to the model with its reason, and it proposes something else, three attempts at most.
6. **Done:** the flight ends as `delivered`, `lost` or `returned`, and the state is counted again.
7. **Recorded:** every step is an event in the log.

### The idea we lead with: built around failure

| What breaks | What the system does |
|---|---|
| The message is unclear | asks, does not guess |
| The model invents a field | a field without a quote from the message is rejected; numbers come from code |
| The model is down or slow | the agent says so and proposes nothing; the queue, the stock and the log stay in SQLite, and work resumes when the model is back |
| Not enough stock or payload | partial delivery, the request stays open |
| The drone is lost | the state is counted again and a retry is proposed |
| The operator rejects a proposal | it is logged with its reason, the model gets the reason and proposes something else; after three rejected attempts the agent stops and waits for the operator |

## 2. The task

Source: `Task-AI-EN.pdf` (BHL, task AI, "Local Agents: Crisis-Resilient Models").

**Must have**

- A working prototype of a local agent (or a simple multi-agent system) that runs on a laptop with no internet.
- A local language model (Ollama, LM Studio or llama.cpp).
- More than a chat: tool calling, local data sources, or multi-step reasoning over local data.
- The agent core speaks ACP (Agent Client Protocol) over stdio and is configured in `~/.jetbrains/acp.json`, so it can be run and tested in a JetBrains IDE.
- Project documentation that describes the dataset used.
- A presentation.
- Everything is created between 12:00 on 5 December and 12:00 on 6 December.

A separate visual interface is allowed if it uses the same agent engine or its local database.

**Deadlines**

| When | What |
|---|---|
| Sat 5 Dec, 14:00 | repository link sent to the organisers |
| Sun 6 Dec, 11:45 | presentation sent to the organisers |
| Sun 6 Dec, 12:00 | work on the project ends |
| Sun 6 Dec, 12:00–13:00 | preliminaries: the jury reads the presentation and the code |
| Sun 6 Dec, 13:30 | finals: 5 minutes to present, 3 minutes of questions |

**Extensions the task suggests, and where we stand**

| Extension | Our status |
|---|---|
| "Black box" audit log | in the MVP: event log with a hash chain |
| Hallucination resistance, pointing to files and sections | in the MVP: quotes from the message, rules cited by file and section |
| Operator control through `session/request_permission` | in the MVP |
| Automatic backup | later |
| Voice input (Whisper) | later |

## 3. Scoring

| Criterion | Weight | How we answer it |
|---|---|---|
| Ingenuity and innovation | 30 % | closed loop from message to flight result; physical budget (weight, battery, fiber); the model never sets a number; built around failure |
| Relevance to the theme (resilience) | 20 % | no network, message chaos, time pressure, scarce stock; the state and the log survive a model outage |
| Practical application | 20 % | measured field accuracy and seconds per message on a 16 GB laptop |
| Design and ease of interaction | 20 % | short commands in the IDE, a fixed proposal card, sources as file and section |
| Completeness and deployment value | 10 % | ACP over stdio with `acp.json`; domain data in files, checks as a list of functions |

## 4. Architecture

Team board with the same picture: https://claude.ai/artifact/NX8S7xvhfmnxwyDz6d8FS8 (ask glhfsox for access).

```
message generator ──► inbox
(later: voice ► whisper.cpp)
                        │
                        ▼
              Intake processor (agent 2)          Ollama, one local model
              model extracts, code checks  ─────► shared by both agents
                        │ writes requests                 ▲
                        ▼                                 │
     ┌──────────── SQLite, one file ◄────────────► Dispatch agent (agent 1)
     │   inbox · requests · stock · fleet          ACP over stdio in the IDE
     │   flights · events · knowledge base         reads state with tools,
     │        ▲                                    proposes one delivery
     │        │ flight reports                            ▲
     │   Drone flight simulator                           │ approve / reject
     ▼                                                 Operator
  ELEOS operator console: reads the store; the operator's decisions and edits
  go back through the store's and the agent's command lines
```

### Parts

| Part | What it does | Runs as |
|---|---|---|
| Message generator | writes radio-style text messages into `inbox` | script |
| Intake processor | turns a message into a request; rejects fields without a quote; sends unclear ones to clarification | background process |
| Dispatch agent | the model composes one delivery from what the tools return (state, score, checks), asks for approval, takes a rejection's reason into the next attempt, reports flight results | process started by the IDE over stdio |
| Ollama | one local model for both agents | local server |
| SQLite store | the only shared state | one file, WAL mode |
| Drone flight simulator | flies approved flights and writes their reports | background process |
| Knowledge base | rule sections the agent cites; loaded from `kb/*.md` into SQLite | table |
| ELEOS operator console | map, queue, messages, flight reports, request history; the operator approves, rejects and edits proposals and requests | local web page (`frontend/`); reads the store, writes only through the store's and the agent's command lines |

### Rules that hold everywhere

- **The model does not set numbers.** Urgency scores and flight checks come from tools written in plain code, so the same state always gives the same score and the same check results.
- **The model makes the plan.** It picks the request and the drone. Which spool reaches and how much of a request fits are numbers, so code computes them for every request (the lightest spool that passes the checks; the most urgent items first, items of one level in turn) and the model may change the load for the operator's reasons. No code picks the request or the drone in its place and no code vetoes its proposal: the operator does.
- **Every extracted field carries a quote** from the message. No quote, no field.
- **State is counted from events.** Per item: `requested`, `delivered`, `in_flight`. Confirmed need = requested − delivered. Planned need = confirmed need − in flight.
- **State lives in SQLite, not in the chat.** Each proposal is rebuilt from the database.
- **A flight status is an event in SQLite.** No Redis. Live drone coordinates stay in the simulator's memory and are not stored.
- **Nothing flies without a human decision.**

### Request states

```
needs_clarification ──answered──► open ──approved──► in_progress ──delivered in full──► closed
                                    ▲                     │
                                    └── lost, returned, or delivered in part
```

A `needs_clarification` request with a location, some items whose quantity is known and at least one item without a quantity can send the known items: the approval splits it in one transaction, the clear part becomes `open` and flies, the unclear items wait in a new `needs_clarification` request (`R-12` → `R-12.1`).

### Flight reports and failed missions

A report is one event per finished flight: outcome (`delivered`, `lost`, `returned`), what was dropped, the cause, the source (simulator or operator).

- `delivered` lowers the need; at zero the request closes.
- `lost` writes off the cargo, the spool and the drone; the need returns to open. The waiting time is not reset.
- `returned` puts the cargo back in stock.
- After `lost`, the agent offers a retry and says what it changed. The operator decides.
- After two losses to one destination, the agent offers no retry on its own.
- A flight with no report for too long is marked overdue, and the operator confirms the outcome.

## 5. Draft interfaces

These were the starting points. The interfaces in use are in `contracts/` ([store](contracts/data/store.md), [inbox](contracts/data/inbox.md), [knowledge base](contracts/data/knowledge-base.md), [agent events](contracts/ai/events.md)); where a draft below differs, the contract is right.

**Request** (written by the intake processor)

```json
{
  "id": "R-12",
  "status": "open",
  "sender": "Birch-2",
  "location": {"x_km": 4.2, "y_km": 6.1, "source": "message", "note": "near the tree line"},
  "casualties": 2,
  "items": [
    {"sku": "tourniquet", "requested": 6, "quote": "need six tourniquets"},
    {"sku": "water_l", "requested": 4, "quote": "four litres of water"}
  ],
  "raw_text": "Base, this is Birch-2, two wounded, need six tourniquets and four litres of water, near the tree line",
  "received_at": "2026-12-05T16:02:11Z",
  "clarification": null
}
```

Settled: the location is a local grid in kilometres from the post, `x_km` east and `y_km` north, stored as two columns of the request.

**Flight report** (written by the simulator or by an operator command)

```json
{
  "flight_id": "F-7",
  "request_id": "R-12",
  "drone_id": "D-3",
  "outcome": "lost",
  "cause": "fiber_break",
  "dropped": [],
  "at_km": 6.1,
  "source": "simulator",
  "reported_at": "2026-12-05T16:19:40Z"
}
```

**Tables**

| Table | Holds |
|---|---|
| `inbox` | raw messages |
| `requests`, `request_items` | parsed requests and their items |
| `stock` | items on hand |
| `fleet`, `spools` | drones and fiber spools, with limits |
| `flights` | approved flights, their load and status |
| `events` | append-only log; each row has the hash of the previous one |
| `kb_sections` | knowledge-base sections: file, section id, text |

**Proposal card** (what the operator sees)

```
NEXT DELIVERY   request R-3 → Willow-6        attempt 1 of 3 · queue place 1 of 4
Send:      6 tourniquet   (all that is still needed)
With:      D-1 · spool-10km · 8.249 km · cargo 0.48 kg
Why:       life_saving +100 · 3 wounded +30 · waiting 0 min +0 = 130   [kb/triage.md#urgency-levels, kb/triage.md#casualties, kb/triage.md#waiting]
Checks:    weight 1.38 of 3 kg OK
           battery 16.498 of 19.2 km OK
           fiber 9.899 of 10 km OK
           stock OK
           need OK
           drone OK
           request OK
Sources:   inbox 3 · stock: tourniquet 40 → 34
```

A card from a real run (06-12). A rejection carries a reason: one of a few preset buttons or the operator's own words.

## 6. Zones and owners

| Owner | Parts | Folder |
|---|---|---|
| glhfsox | dispatch agent; operator flow (retry after a rejection, mission control) | `ai/` |
| oshuptar | intake processor; Ollama setup in Docker | `ai/` |
| spdsslg | message generator; knowledge base; operator console (ELEOS) | `data/`, `frontend/` |
| SviatoslavShpylovyi | SQLite store (request queue and flight register); drone flight simulator | `data/` |

`backend/` is not used for now. The exact path → owner mapping is in `.github/CODEOWNERS`.

## 7. Acceptance criteria

Thresholds marked "target" are proposals to confirm after the first measurement.

**System**

- S1. With Wi-Fi off, the full demo scenario runs end to end; processes connect only to localhost.
- S2. The agent starts from `~/.jetbrains/acp.json` in a JetBrains IDE, and every operator action can be done from the IDE chat. A UI can decide the same proposals and start a round without the IDE: both sides write a decision through `store.decide`, so a proposal is decided once (contracts/ai/events.md, "From a UI").
- S3. For any proposal, `/why` shows the chain message → request → score terms → checks → decision → flight → report, each with its source. Every event stores the hash of the previous one.
- S4. The docs describe the dataset; each zone's `check.sh` passes on a fresh clone without the model.

**Message generator** (spdsslg)

- G1. Writes English radio-style messages into `inbox` at a set pace: clear, noisy, incomplete (no location or no quantity) and repeated ones.
- G2. A labelled set of at least 30 messages with the correct JSON exists, part of it held out.

**Intake processor** (oshuptar)

- I1. Each inbox message becomes one request with who, where, what, how many, casualties; each field carries a quote from the message.
- I2. A message without a location or a quantity becomes `needs_clarification` with the missing field and a draft question. Without a location it is never proposed; an item without a quantity is never loaded, and the items whose quantity is known can fly: approving them splits the request, and the unclear items wait in a new request (`R-12.1`, #40).
- I3. A repeat from the same sender while the request is open updates it; no second request appears.
- I4. On the held-out set: field accuracy ≥ 85 % and ≤ 5 s per message on the demo laptop (target). Measured 06-12 on the dev Mac: 17 of 18 messages with every field right, 4.5 s per message ([ai/eval/results.md](ai/eval/results.md)).
- I5. Uses the same Ollama model as the dispatch agent; starts with one command.

**SQLite store** (SviatoslavShpylovyi)

- D1. One file holds inbox, requests, stock, fleet, flights, events and knowledge-base sections; the schema is in `contracts/` with example rows.
- D2. Per item the store gives requested, delivered and in-flight amounts; request state follows from them.
- D3. Approval is one transaction: request open, stock available, drone free, then the flight is written; otherwise it is refused with a reason.
- D4. Every write appends an event with the previous event's hash.

**Drone flight simulator** (SviatoslavShpylovyi)

- F1. Takes an approved flight, marks it `in_flight`, and after the computed flight time writes a report (`delivered`, `lost` or `returned`, with a cause) picked at random from predefined scenarios; a seed reproduces the run.
- F2. `delivered` lowers the need and closes the request at zero; `lost` writes off cargo, spool and drone and reopens the need; `returned` puts the cargo back.
- F3. A flight with no report after twice the expected time is marked overdue (target).

**Dispatch agent and operator flow** (glhfsox)

- A1. `/next` returns one proposal card: what, where, why (score terms), checks (weight, battery, fiber, stock), sources.
- A2. The same state always gives the same score and the same check results. The proposal is the model's choice and may differ between runs.
- A3. Every proposal card shows the weight, battery, fiber and stock checks as the tools computed them, failed ones included; if the full request does not fit, the agent proposes a part and says what remains.
- A4. Nothing changes until the operator approves through `session/request_permission`. A rejection is logged with its reason and returned to the model, which proposes something else; after three rejected attempts the agent stops and waits for the operator.
- A5. When a flight report arrives, the agent shows a report card. After `lost` it offers a retry and says what changed. After two losses to one destination it offers no retry without an explicit operator decision.
- A6. With Ollama stopped, the agent says the model is unavailable and proposes nothing; no state is lost, and `/next` works again once the model is back.
- A7. `/report` gives the shift summary: requests closed and open, flights delivered and lost, stock used and lost by cause.

**Knowledge base** (spdsslg)

- K1. Rules are loaded from `kb/*.md` into SQLite; each section has a file, a section id and text.
- K2. Every urgency level in the item catalog points to an existing section; `search_kb` finds sections by words.

**Operator console, ELEOS** (spdsslg)

- B1. A page on the same database: map of requests, queue with states, flights, request history; refreshes within 5 s (target). It reads the file and writes only through the store's and the agent's command lines.
- B2. Loads no resource from the internet, map included.

## 8. Scope

**MVP:** one command post, one operator, text messages in English, one carrier (fiber drone), one flight serves one destination.

**Later:** see section 10.

**Not doing:** Redis, cloud deployment, a plugin framework, routes with several stops, other carriers in code, letting the model set scores, picking the request and the drone or vetoing proposals in code, working without the model.

## 9. Assumptions and risks

- Messages reach the command post somehow (a relay). Radio range is outside the system.
- A request can be served only if its location is known: from the message, or from an earlier confirmed place of the same sender.
- Drone and spool numbers (payload, range, weight) are our assumptions, marked as such in the data.
- The model composes the proposal and no code vetoes it, so a proposal can break a limit. Such a proposal goes back to the model once; if it proposes again, the card shows that check as failed, and the operator's decision is the only gate.
- Without Ollama the agents do nothing: no request is parsed and no delivery is proposed.
- Open (06-12): intake takes about 4.5 s per message on the dev Mac (was about 9 s; #80), plus up to 2 s until the next inbox poll, and reads one message at a time: the fourth of a burst of four becomes a request after about 18 s. Not measured on the demo laptop. `/next` takes about 3 s with a short queue and grows with it (7 s with 10 requests, 14 s with 50); past about 54 queued requests the snapshot does not fit the model's window and `/next` fails. The model does not follow a reason that names another request ("send R-12 first"): it proposes the same one again and the round fails. A `needs_clarification` request is answered only in ELEOS (Edit request, #84); the IDE chat has no command for it.
- Ollama in Docker runs on the CPU: about 20 s per message with the first prompt ([ai/eval/results.md](ai/eval/results.md), T4b). The times above are from a native install with the GPU; a CPU-only laptop was not measured since.
- The console's map is a plain km grid; the page loads nothing from the internet.
- Several processes write to one SQLite file. We rely on WAL mode; not tested under load.
- Checked since: tool calling in Ollama works on `qwen3:8b` (`ai/eval/run.py`, ten situations); the model takes 8.6 GB with four windows. Not checked yet: what the JetBrains chat shows when a UI decides a card that is open there.
- The loss limit (two per destination) and the thresholds in section 7 are first guesses.

## 10. Possible extensions

None of this is in the MVP. The order is the order we would build them in.

### 1. Voice input

whisper.cpp turns radio audio into text and writes it into `inbox`; the rest of the pipeline does not change. Recognised words are matched to the nearest item in the catalog. The log keeps both the audio file and the transcript.

### 2. Backup

The database file is the single point of failure. A job copies it to a second disk on a timer and before risky changes. The state can also be rebuilt from the event log.

### 3. Several operators at one command post

One host holds the database and a small server; the agents on the operators' laptops reach it over the local network. A SQLite file must not be shared as a network folder.

- Approval is one transaction on the host, so two operators cannot take the same request, drone or stock. The second one gets a refusal and the next proposal.
- Each operator gets proposals for their own drones.

### 4. Sync between command posts

Each post keeps its own database and works alone. Sync happens whenever a link exists.

- **Exchange:** posts send each other the events the other has not seen ("everything after N"). Events are a few hundred bytes, so any slow channel works: a cable, a radio modem, a USB stick.
- **Stock:** a post writes only its own stock; neighbours hold a read-only copy. There are no stock conflicts.
- **Duplicates:** the same message heard by two posts becomes one request at exchange time: same sender, same items, received within about two minutes. The earlier one stays, so both posts pick the same one without talking.
- **Ownership:** the post the message was addressed to serves it. Another post marks it "overheard" and proposes no flight without a handover or an operator's decision.
- **No double delivery:** planned need counts flights from any post, so a neighbour sees what is already in the air.
- **Shortage:** the planner sees the neighbour's stock and can propose handing the request over or splitting it.
- **Link down:** each post acts on its own requests. A double delivery cannot be fully ruled out; the system shows it after the link is back.
- **Freshness:** a neighbour's data is shown with its age ("post B, 12 minutes ago").

### 5. Trained classifier

A small classifier gives a second urgency signal. When it disagrees with the rules, the request goes to clarification. It never replaces the rules, because a probability explains nothing.

### 6. Messages in Ukrainian

Same pipeline; needs a model that reads Ukrainian well and a labelled set to measure it.

### 7. Smaller ideas

- **Minimum reserve:** stock below a set level is issued only with the operator's explicit decision.
- **Place memory:** the last confirmed place of each sender, with its age; an old entry asks for confirmation.
- **Other carriers:** a truck or a boat is another row of limits in the data and one more check function.
- **Candidate list:** code works out every delivery that passes the checks (request, drone, load) with its score, and the model picks from that list instead of composing a proposal with tools. The choice can then be checked against a closed set, but the list has to be built and rebuilt on every change of state.

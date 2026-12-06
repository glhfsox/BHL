<div align="center">

# ELEOS

**An offline agent for a command post.<br/>It decides which resupply request gets the next drone, and shows why.**

![A real run: radio messages become requests, proposals and flights](docs/img/eleos-run.gif)

<sub>A real run on one laptop, no network: four radio messages → six proposals → six flights delivered in 83 s (sped up).</sub>

</div>

## The problem

Units ask a command post for supplies over the radio. The messages are noisy and incomplete, and they arrive
faster than drones can fly. A fiber-optic drone cannot be jammed, but every flight uses up a spool, and a longer
spool leaves less room for cargo. Someone has to decide who is served first, with which drone, on which spool,
carrying what, with no network and no time.

## What it does

**The model reads and chooses, code counts, a person decides.**

- A local model turns each radio message into a request. Every field keeps the words it was read from; if the
  place or a quantity is missing, the system asks and does not guess.
- Code ranks the requests by written rules and checks each flight: weight, battery, fiber, stock.
- The agent proposes one delivery. The operator approves or rejects it in the JetBrains IDE chat or in the console.
- The flight result updates the state, and every step goes into a hash-chained log.

```mermaid
flowchart LR
  G(["Radio messages"]) --> I["Intake"] --> DB[("SQLite store")]
  DB <--> D["Dispatch agent"] <--> IDE(["JetBrains IDE chat"])
  DB <--> UI(["ELEOS console"])
  DB <--> S["Drone simulator"]
  I -.-> O[["Ollama · qwen3:8b"]]
  D -.-> O
```

## What the operator gets

One card per proposal. The model picked the request and the drone; every number is computed by code and cites its rule.

```
NEXT DELIVERY   request R-3 → Willow-6        attempt 1 of 3 · queue place 1 of 4
Send:      6 tourniquet   (all that is still needed)
With:      D-1 · spool-10km · 8.249 km · cargo 0.48 kg
Why:       life_saving +100 · 3 wounded +30 · waiting 0 min +0 = 130   [kb/triage.md#urgency-levels, ...]
Checks:    weight 1.38 of 3 kg OK · battery 16.498 of 19.2 km OK · fiber 9.899 of 10 km OK
           stock OK · need OK · drone OK · request OK
Sources:   inbox 3 · stock: tourniquet 40 → 34
```

![The ELEOS console: map, queue and messages, one flight in the air](docs/img/eleos-console.png)

## Run it

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 24+ and [Ollama](https://ollama.com). One command, on
Windows, Linux or macOS:

```bash
python3 run.py        # Windows: python run.py
```

The first start downloads the model and the dependencies; after that no network is used. It creates the store,
starts the model, intake, the simulator, the console and the radio traffic, and opens the console at
[localhost:5174](http://localhost:5174). Proposals appear on their requests: approve or reject them there.
Ctrl-C stops everything.

To drive the agent from a JetBrains IDE chat instead, set the path of `ai/run-agent.sh` (Windows: `ai\run-agent.cmd`) in `~/.jetbrains/acp.json`
as in [ai/acp.example.json](ai/acp.example.json), start with `python3 run.py --ide` and type `/next`.

## Measured

One MacBook (Apple M5, 16 GB), `qwen3:8b` on Ollama, no network.

| | |
|---|---|
| Radio message → request | **4.5 s** |
| `/next` → proposal card, queue of 1 · 10 · 50 requests | **3.1** · 7.3 · 14.3 s |
| Held-out messages with every field right | **17 / 18** |
| Dispatch situations passed on the live model | **10 / 10** |
| Numbers set by the model | **0** |

Details: [ai/eval/results.md](ai/eval/results.md) · design and limits: [OVERVIEW.md](OVERVIEW.md).

## The dataset

The radio messages are generated, not recorded: [data/generator/gen.py](data/generator/gen.py) builds each one
from templates (call sign, place, wounded, items, radio noise), with no model involved. So the right answer for
every message is known exactly, down to the words each value is read from. The same seed gives the same messages.

[labelled_messages.json](data/generator/labelled_messages.json) holds 60 of them with their labels: 42 to work
on prompts and 18 held out, used only to report accuracy.

| Kind | Messages | What it is |
|---|---|---|
| clear | 25 | call sign, items with quantities, usually a place and the wounded |
| noisy | 14 | `...`, `[static]`, a cut start, lower case, a misspelt item, a lost call sign or place |
| incomplete | 10 | no place, or an item without a quantity ("a few dressings"): must end in a question |
| repeat | 11 | the same sender again: asks for more, corrects a number, or gives the place |

Places are landmarks ("at the water tower"), grid references ("grid 4.2 6.1"), offsets ("2 km south-west of the
tree line") and places nobody knows ("behind the old barn"). Items are the four in the catalog under their slang
names ("TQs", "mags") and, in 22 cases, things the catalog does not have ("batteries", "splints"). Of the 60
messages, 15 can be served as they are, 34 must end in a question, and 11 are repeats that depend on an earlier one.

One record:

> Cedar-6 here, 2 km south-west of the tree line, 1 casualties [static] need 4 mags [static] twelve litres of water

| Label | Value | Quote |
|---|---|---|
| Sender | Cedar-6 | "Cedar-6 here" |
| Place | landmark `tree line`, 2 km, SW | "2 km south-west of the tree line" |
| Wounded | 1 | "1 casualties" |
| Items | 4 × 5.56 ammunition · 12 × water | "4 mags" · "twelve litres of water" |
| Expected status | `open` | |

The same generator feeds the live system (`gen.py live`). Regenerate the file with
`python3 data/generator/gen.py dataset`; format: [contracts/data/labelled-messages.md](contracts/data/labelled-messages.md).
It is templated English, not real radio traffic: accuracy on it says how the system reads these patterns, not
how it would do in the field.

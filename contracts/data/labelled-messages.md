# Contract: message generator and labelled messages — DRAFT

> **Status: draft.** Owner: spdsslg (`data/generator/`). The record shape and file path are stable; the messages may be regenerated (more kinds of noise, more items).
> Answers G1 and G2 (OVERVIEW.md §7). Used by intake (oshuptar) for I4 (field accuracy, seconds per message).

## The generator writes `inbox`

Messages are built from templates (no model), so the correct extraction of each one is known exactly. Run [the KB loader](knowledge-base.md#loader-rules-settled) first: it creates `inbox`.

```bash
python3 data/generator/gen.py live                     # one message every ~8 s (±50 %), sometimes a burst of 6; Ctrl-C stops
python3 data/generator/gen.py live --pace 3 --count 40 # faster, stop after 40
python3 data/generator/gen.py burst 15                 # 15 messages at once, same received_at
python3 data/generator/gen.py --seed 42 live           # the same messages every run
```

Each message is one `inbox` row: `text`, `kind` (`clear`, `noisy`, `incomplete`, `repeat`), `received_at`, `status = 'pending'` ([inbox.md](inbox.md)). Intake must not read `kind`.

| kind | what it is |
|---|---|
| `clear` | sender, items with quantities, usually a place and wounded. About 1 in 8 has no place. |
| `noisy` | radio noise: `...`, `[static]`, `uh`, a cut start, lower case, a misspelt item (`tourniuets`), a lost part (sender, place or wounded). |
| `incomplete` | no place, or an item without a quantity (`some water`, `a few bandages`). Should end in `needs_clarification`. |
| `repeat` | an earlier sender again: asks for more (`also need 2 more tourniquets`, mode `add`), corrects (`correction, make that 4 TQs`), or gives a place (`we are near the tree line`, no items). |

Places: the store's landmarks (`tree line`, `water tower`, as their aliases), grid references (`grid 4.2 6.1`), places nobody knows (`behind the old barn`), and, in about 1 of 8 placed messages, a distance and direction from a place (`2 km north-east of the water tower`, `3 klicks south of the post`). Items: catalog aliases plus items the catalog does not know (`batteries`, `splints`, `fuel`).

## Labelled set: `data/generator/labelled_messages.json`

60 messages, 18 of them held out (stratified by kind, all four kinds in both parts). Regenerate with `python3 data/generator/gen.py dataset`; `data/generator/check.sh` fails if the committed file is out of date.

One record per message. `id`, `text` and `expected` have the shape of intake's fixtures (`ai/tests/fixtures/intake_messages.json`); `expected` is exactly intake's `Extraction`:

```json
{
  "id": "m001",
  "text": "Base, Pine-1 calling, at the water tower, three wounded, need three boxes of ammo, over",
  "expected": {
    "sender": "Pine-1", "sender_quote": "Base, Pine-1 calling",
    "location": "at the water tower", "location_quote": "at the water tower",
    "x_km": null, "y_km": null, "landmark": "water tower", "offset_km": null, "direction": null,
    "casualties": 3, "casualties_quote": "three wounded",
    "items": [{"name": "ammo", "quantity": 3, "mode": "set", "quote": "three boxes of ammo", "mode_quote": null}]
  },
  "meta": {"kind": "clear", "split": "held_out", "skus": ["ammo_556_box"], "noise": [], "status": "open"}
}
```

- Every quote is the exact text of the message (case included). `location` equals `location_quote`: the place as said, not resolved.
- Place fields, as intake's location step checks them (`ai/intake/location.py`, #64): grid references give `x_km`, `y_km` (first number east, second north) and no landmark; a named place gives `landmark` as written without at/near/by (`tree line`, `old barn`); an offset gives `offset_km` and `direction` (N, NE, E, SE, S, SW, W, NW) plus the landmark it is from (`post` for the post). All five are null without a place.
- `sender` is the call sign as written; `name` is the item as written, misspelling included.
- `meta.skus[i]` is the sku of `items[i]`, or `null` for an item the catalog does not know.
- `meta.status` is what intake should make of the message alone: `needs_clarification` when the place is missing or not a known landmark (store seed aliases, or the post), or a quantity or an item is missing or unknown, else `open`; `null` for a `repeat`, which depends on the earlier request.
- `meta.noise` lists what was done to the message (`lower`, `typo`, `no_location`, `lost_sender`, `repeat:add`, …).
- Only the `held_out` part should be used to report accuracy (I4).

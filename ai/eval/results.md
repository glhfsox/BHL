# Intake prompt evaluation

How to run: [ai/AGENTS.md](../AGENTS.md) (`eval.run_intake`). Labelled set: [intake_set.json](intake_set.json), 42 hand-written messages in 6 categories (phrasing, mode, noise, names, unknown, clarify).

## T4b — prompting strategy (05-12)

**Setup.** `qwen3:8b`, `think=false`, temperature 0, Ollama 0.40.21 in Docker, **CPU only** (Intel Iris Xe, no CUDA). Code: dev `54ab341` plus this branch. Measured **before** the rebase onto #63 (place fields in the schema); the strategies did not change with it, the exact numbers may.

**Method.** One change at a time from the baseline (schema text in the prompt, code maps names to skus, `add` needs cue words, no examples). Each variant ran on the categories it can affect; then the best combination ran on all 42. Numbers are % of messages with the field right; `all` = every field right. A message still wrong after 2 retries is `failed` and scores 0 on every field. Times include retries.

| variant | n | all | status | sender | location | casualties | skus | quantity | mode | unknown | failed | retries | avg s | max s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 42 | 83 | 86 | 86 | 86 | 88 | 86 | 86 | 86 | 86 | 5 | 13 | 28.8 | 103.2 |
| mode_free | 9 | 78 | 89 | 89 | 89 | 89 | 89 | 89 | 78 | 89 | 1 | 3 | 22.1 | 53.0 |
| sku_model | 13 | 85 | 85 | 100 | 100 | 100 | 85 | 85 | 85 | 85 | 0 | 2 | 24.0 | 59.1 |
| sku_both | 13 | 100 | 100 | 100 | 100 | 100 | 100 | 100 | 100 | 100 | 0 | 2 | 32.8 | 122.3 |
| no_schema | 20 | 85 | 85 | 90 | 90 | 90 | 85 | 85 | 85 | 85 | 2 | 7 | 35.2 | 148.5 |
| few_shot | 20 | 85 | 85 | 90 | 90 | 90 | 85 | 85 | 85 | 85 | 2 | 4 | 22.6 | 78.6 |
| **sku_both+no_schema+few_shot** | 42 | **90** | 90 | 90 | 90 | 90 | 90 | 90 | 90 | 90 | 4 | 9 | **22.1** | 80.9 |

Fully right per category:

| variant | phrasing | mode | noise | names | unknown | clarify |
|---|---|---|---|---|---|---|
| baseline | 6/8 | 8/9 | 6/8 | 6/8 | 5/5 | 4/4 |
| mode_free | – | 7/9 | – | – | – | – |
| sku_model | – | – | – | 6/8 | 5/5 | – |
| sku_both | – | – | – | 8/8 | 5/5 | – |
| no_schema | 3/4 | 4/4 | 3/4 | 3/4 | 2/2 | 2/2 |
| few_shot | 3/4 | 4/4 | 4/4 | 2/4 | 2/2 | 2/2 |
| **final** | 6/8 | 9/9 | 7/8 | 7/8 | 5/5 | 4/4 |

On the same 20 core messages the baseline got 16/20 (30 s average); `no_schema` and `few_shot` 17/20.

## Findings

- **Cue rule for `add` stays.** The model quotes free phrases as the cue ("that wasn't enough", "in addition to what we asked"), so natural phrasings pass. With `mode_free` it turned a repeat ("again, need 6 tourniquets, the last drone never came") into `add`, which would double the demand.
- **sku: code first, then the model's pick if the name is close (`sku_both`).** The model alone missed slang and typos ("cats", "turnikets") that the alias list and fuzzy match catch; code alone missed "bandaj" (difflib 0.77 < 0.8). `sku_both` got 13/13 and forced no unknown item (tents, splint, radio batteries, NVGs, stretcher) onto the catalog.
- **No schema text in the prompt.** Ollama `format` alone shapes the reply; accuracy did not drop and the prompt is shorter (the schema is ~1,800 characters of JSON; token count not measured).
- **Two worked examples** cut retries (4 vs 7 on the core set) and time.
- **Most misses were good extractions the validator rejected**, not model errors: quotes with reordered words ("water, 4 litres" quoted as "4 litres of water"), a cut word mended ("...ourniquets"), "birch 2" vs "Birch-2", the "5.56" in "8 magazines of 5.56", and, with the model picking skus, a tidied name ("tq" → "tourniquets"). Validation was relaxed for all of these in the same PR (`intake/validate.py`), **after** the final run above. Replaying the saved replies through the relaxed checks (not a new model run): 3 of the final run's 4 misses pass on the first reply (p2, n6, s1), so about 41/42; the one left (p7) is a model error, sender "Base", which #63's prompt rule targets. None of the 503 quotes accepted before is rejected now. The quote words must still sit next to each other in the message, so a number cannot move to another item ("2 tourniquets and 6 bandages" never gives "6 tourniquets").
- **Speed.** ~20 s per message on this laptop's CPU, far from the T9 target (≤ 5 s). The first message after a prompt change is slow (the prompt is processed from scratch); later ones reuse it (llama.cpp prompt cache, unverified).

**Not yet run on the model:** the prompt after the rebase onto #63 (place fields, examples with them) and the relaxed validation. Only `check.sh` and the replay above cover them; T9 measures again.

**Chosen (T4b):** `intake/prompt.py` `DEFAULT = Variant(sku="both", schema_in_prompt=False, few_shot=2)`, mode rule `cue`. Since #80 below: `few_shot=3`, and the reply holds only words.

**Not covered:** units ("bottles", "25 rounds"), Ukrainian, several items with numbers in one quote ("2 boxes of 5.56 ammo"). The set is small (9 mode messages); T9 adds the labelled set from data/generator.

## #80 — a shorter reply, no retries (06-12)

**Setup.** `qwen3:8b`, `think=false`, temperature 0, Ollama 0.30.11 on the dev Mac (GPU), `OLLAMA_NUM_PARALLEL=4`, window 6144. Before = dev `34154d9`, after = branch `glhfsox/intake-latency`. Three sets: data/generator's held-out 18 (one message at a time: the seconds are real), its train 42 and `intake_set.json` 42 (four at a time: only accuracy and tokens count). `all` = every field right, now including the resolved place and the status against the seed's landmarks.

**Where the time goes.** One call on the old prompt: about 1,000 prompt tokens in 0.2 s (cached after the first message), then 160 reply tokens at 23 tokens a second = 7 s. The speed is the same with the JSON schema, with plain `format: json` and with no format (22.9, 22.9, 22.7 tokens/s), so the schema costs nothing. The time of a call is the length of the reply; a retry is a whole second call, and at temperature 0 it often returns the same reply: 3 of the 8 retried messages got the same reply three times and failed.

**What changed.**
- The model writes only words copied from the message: `sender`, `location`, `landmark`, `casualties_quote`, and per item `name`, `quote`, `mode`, `mode_quote`, `sku`. Gone from the reply: the second copy of each quote, `quantity`, `casualties`, `x_km`, `y_km`, `offset_km`, `direction`. Code reads all of them from the quoted words (it did already, to check the model).
- Validation never asks the model again. An item or a place that is not in the message is dropped and asked about; a made-up callsign or wounded count is dropped and the request is still sent; a number is whatever its quote says. A place with a distance or direction code cannot read for sure ("2 km north, 1 km east of the tower", "500 yards north") asks "Where are you?".
- The prompt lost the rules for the removed fields and got a third example, a message with no callsign and no place (the model used to copy the examples' callsign into such messages).

| set | | all right | failed | retries | avg s | max s | reply tokens per message |
|---|---|---|---|---|---|---|---|
| held-out 18 | before | 16/18 | 1 | 3 | 8.8 | 21.1 | 187 |
| | after | 17/18 | 0 | 0 | 4.1 | 6.4 | 95 |
| intake_set 42 | before | 40/42 | 2 | 8 | – | – | 172 |
| | after | 42/42 | 0 | 0 | – | – | 86 |
| train 42 | after | 40/42 | 0 | 0 | – | – | 89 |

The train set was not run before the change. On the merged code (dev `f2beacd`) the held-out set gave the same 17/18 at 4.5 s on average, 6.6 s at most. `/next` on that code, one attempt on a queue of 1, 10, 18, 30, 50 requests: 3.1, 7.3, 8.4, 10.4, 14.3 s.

**The misses left (3 of 102).**
- m028, m056: "send more liters of water", "need more dressings" (no number). The model says `add`, the label says `set`. The item is unclear either way and gets a question; `merge.py` expects `add` here ("How many more water?"), the generator's label does not. To settle between intake and the generator.
- m008: "four batteries and 2 batteries" read as one unknown item, the label has two. The question is the same.

**Not done, with numbers.**
- Dropping `sku` from the reply (prompt variant `sku="code"`): about 12 tokens, 0.5 s, less per message; scored on the same replies it loses "bandaj" (it becomes "Did you mean bandage?") and nothing else in the 102.
- Several messages at a time in the loop: four at once took about 8 s each, so twice the throughput in a burst, but it takes the Ollama slots `/next` uses.
- On a CPU-only laptop the gain was not measured: the reply is half as long and no message pays for three calls, so about half of 36 s is the estimate.

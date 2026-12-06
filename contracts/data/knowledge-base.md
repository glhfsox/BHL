# Contract: knowledge base and item catalog — DRAFT

> **Status: draft.** Owner: spdsslg (`data/`). Settled: the file format, the table names, the keys (`items.sku`, `drone_types.type_id`, `spool_types.type_id`, `kb_sections.id`), section ids, `source`, section history (SCD type 4). Still open: the numbers, and the points at the end.
> Answers #31 (who owns the item catalog: spdsslg) and #32 (rules as data). Fits the store contract in [store.md](store.md).

## Idea

The rules the dispatch agent cites, and the numbers its code uses, are written by people in `data/kb/*.md`. A loader (`data/kb/load_kb.py`) reads these files and writes them into the shared SQLite file (`BHL_DB_PATH`, see [inbox.md](inbox.md)). Nobody reads the markdown at run time: everyone reads SQLite.

- **Text** of each section → `kb_sections` (for citing and for `search_kb`).
- **Numbers** written in a fenced `toml` block inside a section → typed tables (`urgency_levels`, `items`, `drone_types`, `spool_types`) or `kb_params`.
- Every row that comes from a section carries `kb_ref` = that section's id. This is how the proposal card prints `[kb/triage.md §urgency-levels]`.
- Every value carries `source`: `assumed` (our own guess, OVERVIEW §9) or where it comes from.

## Source format (`data/kb/*.md`)

Markdown with one optional fenced `toml` block per section (settled: markdown, not TOML only, because citations and the dataset documentation open as readable pages).

Every file has the same structure:
- `# Title` once, then sections.
- Each section starts with `## Heading {#slug}`. The slug is `[a-z0-9-]+` and is the section's permanent id. Its id in the database is `kb/<file>#<slug>`, as text (settled). Ids never change once they exist: they end up on the proposal card and in the audit log.
- Below the heading: prose (the rule, why, where the numbers come from), then at most one `toml` block.
- A `toml` block may only use `[[urgency_levels]]`, `[[items]]`, `[[drone_types]]`, `[[spool_types]]`, `[params]`. Each row it holds gets `kb_ref` = the section's id.
- The loader never reads values from the prose; the prose is stored as it is.

````markdown
## Urgency levels {#urgency-levels}

A request takes the level of its most urgent item. Life-saving items stop bleeding or keep the airway open...

```toml
[[urgency_levels]]
id = "life_saving"
points = 100
description = "stops bleeding, keeps the airway open"

[[urgency_levels]]
id = "ammunition"
points = 60
description = "ammunition and weapons parts"
```

## Casualties {#casualties}

Each wounded person adds points, up to a cap.

```toml
[params]
casualty_points = { value = 10, unit = "points" }
casualty_cap    = { value = 50, unit = "points" }
```
````

- A `toml` block is optional: a section can be text only.
- `source` (text, settled) says where a value comes from: `"assumed"` for our own guess, or a reference such as `"manufacturer spec"`. It defaults to `"assumed"`.
- Files: `triage.md` (urgency, unclear items, casualties, waiting, how terms combine, tie-break), `catalog.md` (items), `fleet.md` (grid and distance, drone and spool types), `operations.md` (loss limit, partial delivery, overdue).

## Tables

Ten tables (with `kb_migrations`) plus one search index. All are written only by the loader; everyone else reads.

### `kb_sections` — rule text

```sql
CREATE TABLE kb_sections (
  id        TEXT PRIMARY KEY,  -- 'kb/triage.md#urgency-levels'
  file      TEXT NOT NULL,     -- 'kb/triage.md'
  slug      TEXT NOT NULL,     -- 'urgency-levels'
  title     TEXT NOT NULL,     -- 'Urgency levels'
  text      TEXT NOT NULL,     -- section text, toml block removed
  version   INTEGER NOT NULL,  -- current version, see kb_section_versions
  hash      TEXT NOT NULL,     -- sha256 (first 12 hex) of the section's raw markdown, toml block included
  loaded_at TEXT NOT NULL      -- ISO-8601 UTC of the load that created the current version
);
CREATE VIRTUAL TABLE kb_fts USING fts5(title, text, content = 'kb_sections', content_rowid = 'rowid');
```

| id | file | slug | title | text | version | hash | loaded_at |
|---|---|---|---|---|---|---|---|
| kb/triage.md#urgency-levels | kb/triage.md | urgency-levels | Urgency levels | A request takes the level of its most urgent item... | 1 | 3f9a0c1d22be | 2026-12-05T16:40:00Z |

`kb_sections` holds only the current version, so its `id` stays unique and the other KB tables keep simple foreign keys to it.

### `kb_section_versions` — every version ever loaded (SCD type 4)

```sql
CREATE TABLE kb_section_versions (
  section_id TEXT    NOT NULL,  -- 'kb/triage.md#casualties' (no FK: history outlives a removed section)
  version    INTEGER NOT NULL,  -- 1, 2, 3 … per section
  hash       TEXT    NOT NULL,  -- how the loader sees that the section changed
  title      TEXT    NOT NULL,
  raw        TEXT    NOT NULL,  -- the section's full markdown, toml block with its numbers included
  loaded_at  TEXT    NOT NULL,
  PRIMARY KEY (section_id, version)
);
```

| section_id | version | hash | title | raw | loaded_at |
|---|---|---|---|---|---|
| kb/triage.md#casualties | 1 | 3f9a0c1d22be | Casualties | Each wounded person adds points… `casualty_points = { value = 10 … }` | 2026-12-05T16:40:00Z |
| kb/triage.md#casualties | 2 | b71e44a0c913 | Casualties | Each wounded person adds points… `casualty_points = { value = 15 … }` | 2026-12-05T18:02:00Z |

**Rule version (settled).**
- Append-only: the loader adds a row when a section's hash differs from its latest version, and never changes or deletes rows. All history is kept (no pruning; a section is about 0.5 KB).
- The numbers live in the section's `toml` block, so changing any number makes a new version.
- **Whoever logs a score or a check records `kb_ref` and `kb_version`** (two fields, e.g. `kb/triage.md#casualties`, `1`). `/why` then shows the exact text and numbers used:

```sql
SELECT title, raw FROM kb_section_versions WHERE section_id = ? AND version = ?;
```

- A new database starts every section at version 1; the audit log lives in the same file, so they stay consistent.

`search_kb` (K2):
```sql
SELECT s.id, s.title, snippet(kb_fts, 1, '[', ']', '…', 12) AS hit
FROM kb_fts JOIN kb_sections s ON s.rowid = kb_fts.rowid
WHERE kb_fts MATCH ? ORDER BY rank LIMIT 5;
```

### `urgency_levels` — first score term

```sql
CREATE TABLE urgency_levels (
  id          TEXT PRIMARY KEY,
  points      REAL NOT NULL,
  description TEXT NOT NULL,     -- which items belong
  source      TEXT NOT NULL DEFAULT 'assumed',
  kb_ref      TEXT NOT NULL REFERENCES kb_sections(id)
);
```

| id | points | description | source | kb_ref |
|---|---|---|---|---|
| life_saving | 100 | stops bleeding, keeps the airway open | assumed | kb/triage.md#urgency-levels |
| ammunition | 60 | ammunition and weapons parts | assumed | kb/triage.md#urgency-levels |
| water_food | 30 | drinking water and food | assumed | kb/triage.md#urgency-levels |
| other | 10 | everything else | assumed | kb/triage.md#urgency-levels |

### `items` — item catalog (#31)

```sql
CREATE TABLE items (
  sku            TEXT PRIMARY KEY,                  -- join key for request items, stock, flight cargo
  name           TEXT NOT NULL,
  unit           TEXT NOT NULL,                     -- 'pcs', 'l', 'kg', 'box'
  unit_weight_kg REAL NOT NULL,
  urgency_level  TEXT NOT NULL REFERENCES urgency_levels(id),
  source         TEXT NOT NULL DEFAULT 'assumed',   -- for unit_weight_kg
  kb_ref         TEXT NOT NULL REFERENCES kb_sections(id)  -- the catalog section that defines the item
);
```

| sku | name | unit | unit_weight_kg | urgency_level | source | kb_ref |
|---|---|---|---|---|---|---|
| tourniquet | Tourniquet | pcs | 0.08 | life_saving | assumed | kb/catalog.md#medical |
| bandage | Pressure bandage | pcs | 0.1 | life_saving | assumed | kb/catalog.md#medical |
| water_l | Drinking water | l | 1.0 | water_food | assumed | kb/catalog.md#water-food |
| ammo_556_box | 5.56 ammunition, box of 30 | box | 0.5 | ammunition | assumed | kb/catalog.md#ammunition |

Every item has exactly one urgency level. Two required foreign keys (settled): `urgency_level` → the level, which the score cites (`items → urgency_levels.kb_ref`); `kb_ref` → the catalog section that describes the item (what it is, its unit, where the weight comes from).

### `item_aliases` — words that mean an item (intake, later voice)

```sql
CREATE TABLE item_aliases (
  alias TEXT PRIMARY KEY,                       -- lower case; one alias, one item
  sku   TEXT NOT NULL REFERENCES items(sku)
);
```

| alias | sku |
|---|---|
| tourniquet | tourniquet |
| tourniquets | tourniquet |
| tq | tourniquet |
| water | water_l |
| litres of water | water_l |

The loader adds each item's `sku` and lower-case `name` as aliases automatically. In `catalog.md` aliases are a list on the item: `aliases = ["tq", "tourniquets"]`.

### `kb_params` — single values and named rules

```sql
CREATE TABLE kb_params (
  key        TEXT PRIMARY KEY,
  value_num  REAL,
  value_text TEXT,
  unit       TEXT,
  source     TEXT NOT NULL DEFAULT 'assumed',
  kb_ref     TEXT NOT NULL REFERENCES kb_sections(id),
  CHECK ((value_num IS NULL) <> (value_text IS NULL))   -- exactly one is set
);
```

Each key always has the same type, so the reader knows which column to read. Starting values from #32:

| key | value_num | value_text | unit | kb_ref |
|---|---|---|---|---|
| casualty_points | 10 | | points per casualty | kb/triage.md#casualties |
| casualty_cap | 50 | | points | kb/triage.md#casualties |
| waiting_points_per_min | 0.5 | | points per minute | kb/triage.md#waiting |
| waiting_cap | 60 | | points | kb/triage.md#waiting |
| score_combine | | sum | | kb/triage.md#combining |
| request_level | | highest_item | | kb/triage.md#combining |
| tie_break | | older_first | | kb/triage.md#tie-break |
| loss_limit | 2 | | lost flights per destination | kb/operations.md#loss-limit |
| partial_cut_order | | lowest_urgency_first | | kb/operations.md#partial-delivery |
| overdue_factor | 2 | | × expected flight time | kb/operations.md#overdue |
| post_x_km | 0 | | km | kb/fleet.md#grid |
| post_y_km | 0 | | km | kb/fleet.md#grid |
| distance | | straight_line | | kb/fleet.md#grid |

All `source = 'assumed'`.

### `drone_types` — limits per drone model (individual drones are the store's `fleet`, #33)

```sql
CREATE TABLE drone_types (
  type_id         TEXT PRIMARY KEY,
  name            TEXT NOT NULL,
  payload_kg      REAL NOT NULL,      -- cargo plus spool
  range_km        REAL NOT NULL,      -- one battery, does not depend on load
  battery_reserve REAL NOT NULL,      -- share kept unused, 0.2 = 20 %
  round_trip      INTEGER NOT NULL,   -- 1 = returns after the drop
  speed_kmh       REAL NOT NULL,
  source          TEXT NOT NULL DEFAULT 'assumed',
  kb_ref          TEXT NOT NULL REFERENCES kb_sections(id)
);
```

| type_id | name | payload_kg | range_km | battery_reserve | round_trip | speed_kmh | source | kb_ref |
|---|---|---|---|---|---|---|---|---|
| fpv-fiber-10 | Fiber FPV, 10 km class | 3.0 | 24 | 0.2 | 1 | 60 | assumed | kb/fleet.md#drone-types |

### `spool_types` — fiber spools (spool stock is the store's `spools`, #33)

```sql
CREATE TABLE spool_types (
  type_id      TEXT PRIMARY KEY,
  length_km    REAL NOT NULL,
  weight_kg    REAL NOT NULL,
  slack_factor REAL NOT NULL,         -- km of fiber per km of straight-line distance
  spent        INTEGER NOT NULL,      -- 1 = used up on every flight
  source       TEXT NOT NULL DEFAULT 'assumed',
  kb_ref       TEXT NOT NULL REFERENCES kb_sections(id)
);
```

| type_id | length_km | weight_kg | slack_factor | spent | source | kb_ref |
|---|---|---|---|---|---|---|
| spool-5km | 5 | 0.5 | 1.2 | 1 | assumed | kb/fleet.md#spool-types |
| spool-10km | 10 | 0.9 | 1.2 | 1 | assumed | kb/fleet.md#spool-types |

## How the other zones connect

| Their table (owner) | Column | Points to |
|---|---|---|
| `request_items` (store) | `sku` | `items.sku` |
| `stock` (store) | `sku` | `items.sku` |
| `flight_cargo` (store) | `sku` | `items.sku` |
| `fleet` (store) | `type_id` | `drone_types.type_id` |
| `spools`, `flights` (store) | `spool_type_id` | `spool_types.type_id` |
| `events.payload` (store) | score terms and checks | `kb_ref` + `kb_version` → `kb_section_versions`, as values, no foreign key |

## Loader rules (settled)

```bash
python3 data/kb/load_kb.py                 # BHL_DB_PATH, default data/var/bhl.db (relative paths from the repo root)
python3 data/kb/load_kb.py --db /tmp/x.db  # another file
```

Run it before the store's `init` (the store's tables point to `items`, `inbox`, `drone_types`, `spool_types`). Every run, in **one transaction** (`BEGIN IMMEDIATE`); any error rolls back the whole run and nothing changes:

1. **Schema migrations.** Applies the numbered schema steps not yet recorded in `kb_migrations(version, applied_at)`. Step 1 creates every table in this contract and in [inbox.md](inbox.md). A later step changes the tables of an existing file (e.g. `ALTER TABLE … ADD COLUMN`), so nobody has to delete `bhl.db`. Not `PRAGMA user_version`: the file is shared with the store.
2. **Read and validate** `data/kb/*.md` in sorted file order (`README.md` excluded), all before writing anything. It fails on: a `##` heading without `{#slug}`; a duplicate section id; a `toml` block that does not parse, has an unknown table or field, or misses a required field; a duplicate key (`sku`, `type_id`, level id, param key); an item with an unknown urgency level; one alias for two items; a param that is not `{ value = number or text }`; a param the other zones read (the keys in the `kb_params` table above) missing.
3. **Write only what changed.** A section whose hash is unchanged is not touched (`loaded_at` and `version` stay). A changed or new section gets a new `kb_section_versions` row and `kb_sections.version` + 1. Other rows are upserted by key; rows no longer in the files are deleted.
4. **Refuse to remove what the store uses.** Deleting an `sku`, drone type or spool type that a store table still references fails with a message naming it.
5. **Rebuild** `kb_fts`.

So the result is deterministic: the same files give the same rows, and running twice in a row changes nothing. All history is kept (no pruning).

From Python (stdlib only), with `data/kb` on `sys.path`: `import load_kb; load_kb.load(db_path)` returns a summary; `load_kb.search(conn, "bleeding wound")` runs `search_kb` with each word quoted.

## Open points (not settled)

1. **The numbers** are the starting guesses from #32 and are all `assumed`.

Settled: no link between drone and spool types (any spool fits any drone; the weight check decides per flight). #40: sections `kb/triage.md#unclear-items` and `kb/triage.md#waiting` state that an item waiting for a quantity still scores through its urgency level, and that waiting time counts from the first message, not reset by a clarification or a split.

Landmarks (#29) are in the store ([store.md](store.md)), not here.

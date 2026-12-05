-- Knowledge-base tables with the example rows of contracts/data/knowledge-base.md, for tests and for trying the agent
-- by hand until the KB loader (data/kb/load_kb.py, spdsslg) exists. Not the real rules: every number is assumed.
CREATE TABLE IF NOT EXISTS urgency_levels (id TEXT PRIMARY KEY, points REAL NOT NULL, description TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items (sku TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL,
  unit_weight_kg REAL NOT NULL, urgency_level TEXT NOT NULL REFERENCES urgency_levels(id),
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kb_params (key TEXT PRIMARY KEY, value_num REAL, value_text TEXT, unit TEXT,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS drone_types (type_id TEXT PRIMARY KEY, name TEXT NOT NULL, payload_kg REAL NOT NULL,
  range_km REAL NOT NULL, battery_reserve REAL NOT NULL, round_trip INTEGER NOT NULL, speed_kmh REAL NOT NULL,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spool_types (type_id TEXT PRIMARY KEY, length_km REAL NOT NULL, weight_kg REAL NOT NULL,
  slack_factor REAL NOT NULL, spent INTEGER NOT NULL, source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
-- inbox is spdsslg's too (contracts/data/inbox.md); the store links requests to it.
CREATE TABLE IF NOT EXISTS inbox (id INTEGER PRIMARY KEY, text TEXT NOT NULL, sender TEXT, kind TEXT,
  received_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT, processed_at TEXT);
INSERT OR IGNORE INTO urgency_levels (id, points, description, kb_ref) VALUES
  ('life_saving', 100, 'stops bleeding, keeps the airway open', 'kb/triage.md#urgency-levels'),
  ('ammunition', 60, 'ammunition and weapons parts', 'kb/triage.md#urgency-levels'),
  ('water_food', 30, 'drinking water and food', 'kb/triage.md#urgency-levels'),
  ('other', 10, 'everything else', 'kb/triage.md#urgency-levels');
INSERT OR IGNORE INTO items (sku, name, unit, unit_weight_kg, urgency_level, kb_ref) VALUES
  ('tourniquet', 'Tourniquet', 'pcs', 0.08, 'life_saving', 'kb/catalog.md#medical'),
  ('bandage', 'Pressure bandage', 'pcs', 0.1, 'life_saving', 'kb/catalog.md#medical'),
  ('water_l', 'Drinking water', 'l', 1.0, 'water_food', 'kb/catalog.md#water-food'),
  ('ammo_556_box', '5.56 ammunition, box of 30', 'box', 0.5, 'ammunition', 'kb/catalog.md#ammunition');
INSERT OR IGNORE INTO kb_params (key, value_num, value_text, kb_ref) VALUES
  ('casualty_points', 10, NULL, 'kb/triage.md#casualties'), ('casualty_cap', 50, NULL, 'kb/triage.md#casualties'),
  ('waiting_points_per_min', 0.5, NULL, 'kb/triage.md#waiting'), ('waiting_cap', 60, NULL, 'kb/triage.md#waiting'),
  ('score_combine', NULL, 'sum', 'kb/triage.md#combining'),
  ('request_level', NULL, 'highest_item', 'kb/triage.md#combining'),
  ('tie_break', NULL, 'older_first', 'kb/triage.md#tie-break'),
  ('loss_limit', 2, NULL, 'kb/operations.md#loss-limit'),
  ('post_x_km', 0, NULL, 'kb/fleet.md#grid'), ('post_y_km', 0, NULL, 'kb/fleet.md#grid'),
  ('distance', NULL, 'straight_line', 'kb/fleet.md#grid');
INSERT OR IGNORE INTO drone_types (type_id, name, payload_kg, range_km, battery_reserve, round_trip, speed_kmh, kb_ref)
  VALUES ('fpv-fiber-10', 'Fiber FPV, 10 km class', 3.0, 24, 0.2, 1, 60, 'kb/fleet.md#drone-types');
INSERT OR IGNORE INTO spool_types (type_id, length_km, weight_kg, slack_factor, spent, kb_ref) VALUES
  ('spool-5km', 5, 0.5, 1.2, 1, 'kb/fleet.md#spool-types'), ('spool-10km', 10, 0.9, 1.2, 1, 'kb/fleet.md#spool-types');

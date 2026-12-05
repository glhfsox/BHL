-- Minimal copies of tables owned by spdsslg (contracts/data/inbox.md,
-- contracts/data/knowledge-base.md), so store tests run without the KB loader.
CREATE TABLE inbox (id INTEGER PRIMARY KEY, text TEXT NOT NULL, sender TEXT, kind TEXT, received_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, error TEXT, processed_at TEXT);
CREATE TABLE items (sku TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL, unit_weight_kg REAL NOT NULL,
  urgency_level TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE drone_types (type_id TEXT PRIMARY KEY, name TEXT NOT NULL, payload_kg REAL NOT NULL, range_km REAL NOT NULL,
  battery_reserve REAL NOT NULL, round_trip INTEGER NOT NULL, speed_kmh REAL NOT NULL,
  source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
CREATE TABLE spool_types (type_id TEXT PRIMARY KEY, length_km REAL NOT NULL, weight_kg REAL NOT NULL,
  slack_factor REAL NOT NULL, spent INTEGER NOT NULL, source TEXT NOT NULL DEFAULT 'assumed', kb_ref TEXT NOT NULL);
INSERT INTO items VALUES
  ('tourniquet', 'Tourniquet', 'pcs', 0.08, 'life_saving', 'assumed', 'kb/catalog.md#medical'),
  ('bandage', 'Pressure bandage', 'pcs', 0.1, 'life_saving', 'assumed', 'kb/catalog.md#medical'),
  ('water_l', 'Drinking water', 'l', 1.0, 'water_food', 'assumed', 'kb/catalog.md#water-food'),
  ('ammo_556_box', '5.56 ammunition, box of 30', 'box', 0.5, 'ammunition', 'assumed', 'kb/catalog.md#ammunition');
INSERT INTO drone_types VALUES ('fpv-fiber-10', 'Fiber FPV, 10 km class', 3.0, 24, 0.2, 1, 60, 'assumed', 'kb/fleet.md#drone-types');
INSERT INTO spool_types VALUES
  ('spool-5km', 5, 0.5, 1.2, 1, 'assumed', 'kb/fleet.md#spool-types'),
  ('spool-10km', 10, 0.9, 1.2, 1, 'assumed', 'kb/fleet.md#spool-types');

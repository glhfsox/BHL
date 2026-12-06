-- Store tables (owner SviatoslavShpylovyi). Contract: contracts/data/store.md.
-- References tables owned by others in the same file:
--   inbox                          contracts/data/inbox.md          (spdsslg)
--   items, drone_types, spool_types contracts/data/knowledge-base.md (spdsslg, written by data/kb/load_kb.py)
-- Idempotent: safe to run on every start.

-- Requests ------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS requests (
  id              TEXT PRIMARY KEY,                -- 'R-12'
  status          TEXT NOT NULL CHECK (status IN ('needs_clarification', 'open')),
                                                   -- intake's verdict; in_progress/closed come from v_request_state
  sender          TEXT,                            -- 'Birch-2'
  sender_quote    TEXT,
  x_km            REAL,                            -- local grid, post at (0, 0); NULL until known
  y_km            REAL,
  location_source TEXT CHECK (location_source IN ('message', 'landmark', 'last_place', 'operator')),
  location_note   TEXT,                            -- 'near the tree line'
  casualties      INTEGER NOT NULL DEFAULT 0 CHECK (casualties >= 0),
  casualties_quote TEXT,
  clarification   TEXT,                            -- draft question when status = needs_clarification
  held_at         TEXT,                            -- set by hold_request, cleared by release_request (#33)
  held_reason     TEXT,
  split_from      TEXT REFERENCES requests(id),    -- set by split_and_approve (#40)
  cancelled_at    TEXT,                            -- set by cancel_request (#84): closed, leaves the queue
  cancelled_reason TEXT,
  merged_into     TEXT REFERENCES requests(id),    -- set when the cancel was a merge (#84)
  received_at     TEXT NOT NULL,                   -- first message
  updated_at      TEXT NOT NULL,                   -- last change by intake (#33: ends a "skip" early)
  CHECK ((x_km IS NULL) = (y_km IS NULL))
);
CREATE INDEX IF NOT EXISTS requests_sender ON requests (sender);

CREATE TABLE IF NOT EXISTS request_items (
  request_id TEXT NOT NULL REFERENCES requests(id),
  sku        TEXT NOT NULL REFERENCES items(sku),
  requested  INTEGER NOT NULL CHECK (typeof(requested) = 'integer' AND requested > 0),
  quote      TEXT NOT NULL,                        -- no quote, no field
  PRIMARY KEY (request_id, sku)
);

-- Items named without a quantity ("and some water", #40). Never count toward
-- need or stock; split_and_approve moves them to a new request.
CREATE TABLE IF NOT EXISTS request_unclear_items (
  request_id TEXT NOT NULL REFERENCES requests(id),
  sku        TEXT NOT NULL REFERENCES items(sku),
  quote      TEXT NOT NULL,                        -- 'and some water'
  question   TEXT NOT NULL,                        -- 'How much water?'
  PRIMARY KEY (request_id, sku)
);

-- Several inbox messages can feed one request (a repeat updates it, I3).
CREATE TABLE IF NOT EXISTS request_messages (
  request_id TEXT NOT NULL REFERENCES requests(id),
  inbox_id   INTEGER NOT NULL REFERENCES inbox(id),
  PRIMARY KEY (request_id, inbox_id)
);

-- Landmarks (#29): rows come from intake (oshuptar) -------------------------

CREATE TABLE IF NOT EXISTS landmarks (
  name TEXT PRIMARY KEY,                           -- 'tree_line'
  x_km REAL NOT NULL,
  y_km REAL NOT NULL,
  note TEXT
);
CREATE TABLE IF NOT EXISTS landmark_aliases (
  alias TEXT PRIMARY KEY CHECK (alias = lower(alias)), -- 'the tree line'
  name  TEXT NOT NULL REFERENCES landmarks(name)
);

-- Stock, fleet, spools: starting state; current amounts are views ---------

CREATE TABLE IF NOT EXISTS stock (
  sku         TEXT PRIMARY KEY REFERENCES items(sku),
  initial_qty INTEGER NOT NULL CHECK (initial_qty >= 0)
);

CREATE TABLE IF NOT EXISTS fleet (
  drone_id      TEXT PRIMARY KEY,                  -- 'D-3'
  type_id       TEXT NOT NULL REFERENCES drone_types(type_id),
  status        TEXT NOT NULL DEFAULT 'ready'
                CHECK (status IN ('ready', 'in_flight', 'lost', 'maintenance')),
  status_reason TEXT,
  battery_pct   REAL NOT NULL DEFAULT 100
);

CREATE TABLE IF NOT EXISTS spools (
  spool_type_id TEXT PRIMARY KEY REFERENCES spool_types(type_id),
  initial_qty   INTEGER NOT NULL CHECK (initial_qty >= 0)
);

-- Flights ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS flights (
  flight_id     TEXT PRIMARY KEY,                  -- 'F-7'
  request_id    TEXT NOT NULL REFERENCES requests(id),
  drone_id      TEXT NOT NULL REFERENCES fleet(drone_id),
  spool_type_id TEXT NOT NULL REFERENCES spool_types(type_id),
  dest_x_km     REAL NOT NULL,
  dest_y_km     REAL NOT NULL,
  distance_km   REAL NOT NULL,                     -- straight line from the post
  cargo_kg      REAL NOT NULL,                     -- items only, spool not included
  status        TEXT NOT NULL DEFAULT 'approved'
                CHECK (status IN ('approved', 'in_flight', 'overdue', 'delivered', 'lost', 'returned')),
  approved_at   TEXT NOT NULL,
  departed_at   TEXT,
  expected_min  REAL,
  ended_at      TEXT,
  outcome       TEXT CHECK (outcome IN ('delivered', 'lost', 'returned')),
  cause         TEXT,
  at_km         REAL,
  report_source TEXT CHECK (report_source IN ('simulator', 'operator'))
);
CREATE INDEX IF NOT EXISTS flights_status ON flights (status);
CREATE INDEX IF NOT EXISTS flights_request ON flights (request_id);

CREATE TABLE IF NOT EXISTS flight_cargo (
  flight_id TEXT NOT NULL REFERENCES flights(flight_id),
  sku       TEXT NOT NULL REFERENCES items(sku),
  loaded    INTEGER NOT NULL CHECK (typeof(loaded) = 'integer' AND loaded > 0),
  dropped   INTEGER CHECK (dropped >= 0 AND dropped <= loaded),  -- set by the report
  PRIMARY KEY (flight_id, sku)
);

-- Events: append-only, hash chain (D4). Write only through store.append_event.

CREATE TABLE IF NOT EXISTS events (
  id         INTEGER PRIMARY KEY,                  -- readers poll WHERE id > :cursor
  type       TEXT NOT NULL,
  request_id TEXT,                                 -- no FK: events outlive edits
  flight_id  TEXT,                                 -- NULL except on approval and flight events (#33)
  payload    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload)),
  at         TEXT NOT NULL,
  prev_hash  TEXT NOT NULL,
  hash       TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS events_request ON events (request_id, type);
CREATE INDEX IF NOT EXISTS events_flight ON events (flight_id);
CREATE UNIQUE INDEX IF NOT EXISTS events_one_report ON events (flight_id) WHERE type = 'flight_report';

CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;

-- Views: state counted from flights (D2) --------------------------------------

-- Per request item: requested, delivered, in flight, and the needs.
CREATE VIEW IF NOT EXISTS v_item_amounts AS
SELECT ri.request_id,
       ri.sku,
       ri.requested,
       COALESCE(SUM(CASE WHEN f.status = 'delivered' THEN fc.dropped END), 0) AS delivered,
       COALESCE(SUM(CASE WHEN f.status IN ('approved', 'in_flight', 'overdue') THEN fc.loaded END), 0) AS in_flight
FROM request_items ri
LEFT JOIN flights f       ON f.request_id = ri.request_id
LEFT JOIN flight_cargo fc ON fc.flight_id = f.flight_id AND fc.sku = ri.sku
GROUP BY ri.request_id, ri.sku;

CREATE VIEW IF NOT EXISTS v_item_needs AS
SELECT request_id, sku, requested, delivered, in_flight,
       MAX(requested - delivered, 0)             AS confirmed_need,
       MAX(requested - delivered - in_flight, 0) AS planned_need
FROM v_item_amounts;

-- needs_clarification · open · in_progress · closed, plus held and cancelled.
-- init_db drops this view first, so a changed definition reaches an old file.
CREATE VIEW IF NOT EXISTS v_request_state AS
SELECT r.id AS request_id,
       CASE
         WHEN r.cancelled_at IS NOT NULL THEN 'closed'
         WHEN r.status = 'needs_clarification' THEN 'needs_clarification'
         WHEN COALESCE(SUM(n.in_flight), 0) > 0 THEN 'in_progress'
         WHEN COALESCE(SUM(n.confirmed_need), 0) = 0 AND COUNT(n.sku) > 0 THEN 'closed'
         ELSE 'open'
       END AS state,
       r.held_at IS NOT NULL AS held,
       r.cancelled_at IS NOT NULL AS cancelled,
       COALESCE(SUM(n.confirmed_need), 0) AS confirmed_need,
       COALESCE(SUM(n.planned_need), 0)   AS planned_need,
       r.received_at,
       r.updated_at
FROM requests r
LEFT JOIN v_item_needs n ON n.request_id = r.id
GROUP BY r.id;

-- On hand = initial − cargo out or lost − cargo dropped. Returned cargo and
-- undropped cargo of a delivered (round-trip) flight come back.
CREATE VIEW IF NOT EXISTS v_stock AS
SELECT s.sku,
       s.initial_qty,
       s.initial_qty
         - COALESCE(SUM(CASE WHEN f.status IN ('approved', 'in_flight', 'overdue', 'lost') THEN fc.loaded
                             WHEN f.status = 'delivered' THEN fc.dropped
                             ELSE 0 END), 0) AS on_hand,
       COALESCE(SUM(CASE WHEN f.status = 'lost' THEN fc.loaded END), 0) AS lost
FROM stock s
LEFT JOIN flight_cargo fc ON fc.sku = s.sku
LEFT JOIN flights f       ON f.flight_id = fc.flight_id
GROUP BY s.sku;

-- A spool is spent on every flight that was approved.
CREATE VIEW IF NOT EXISTS v_spools AS
SELECT sp.spool_type_id,
       sp.initial_qty,
       sp.initial_qty - COUNT(f.flight_id) AS on_hand
FROM spools sp
LEFT JOIN flights f ON f.spool_type_id = sp.spool_type_id
GROUP BY sp.spool_type_id;

-- Flights with their request, for the dashboard and report cards.
CREATE VIEW IF NOT EXISTS v_flights_live AS
SELECT f.*, r.sender, d.type_id AS drone_type,
       (SELECT json_group_object(fc.sku, json_object('loaded', fc.loaded, 'dropped', fc.dropped))
          FROM flight_cargo fc WHERE fc.flight_id = f.flight_id) AS cargo
FROM flights f
JOIN requests r ON r.id = f.request_id
JOIN fleet d    ON d.drone_id = f.drone_id;

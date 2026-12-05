import { mkdtempSync, readFileSync, renameSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

import { afterAll, beforeAll, describe, expect, it } from "vitest";

import { createSqliteSource, readSnapshot } from "@/monitor/sqlite-source";

const SCHEMA = readFileSync(resolve(__dirname, "../../../data/store/store/schema.sql"), "utf8");

// Minimal versions of the tables owned by the KB loader and intake (see the contracts).
const FOREIGN_TABLES = `
CREATE TABLE items (sku TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL);
CREATE TABLE drone_types (type_id TEXT PRIMARY KEY);
CREATE TABLE spool_types (type_id TEXT PRIMARY KEY);
CREATE TABLE inbox (id INTEGER PRIMARY KEY, text TEXT NOT NULL, received_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending');
`;

const SEED = `
INSERT INTO items VALUES ('bandage', 'Bandage', 'pcs'), ('water_l', 'Water', 'l');
INSERT INTO drone_types VALUES ('quad');
INSERT INTO spool_types VALUES ('spool-10km');
INSERT INTO fleet (drone_id, type_id) VALUES ('D-1', 'quad'), ('D-2', 'quad');
INSERT INTO inbox VALUES (1, 'Birch-2: need five bandages near the tree line', '2026-12-05T10:00:00Z', 'done');

INSERT INTO requests (id, status, sender, sender_quote, x_km, y_km, location_note, casualties,
                      casualties_quote, received_at, updated_at)
VALUES ('R-1', 'open', 'Birch-2', 'Birch-2', 3.25, 4.5, 'near the tree line', 2, 'two wounded',
        '2026-12-05T10:00:00Z', '2026-12-05T10:00:00Z');
INSERT INTO request_items VALUES ('R-1', 'bandage', 5, 'five bandages'), ('R-1', 'water_l', 2, 'two liters');
INSERT INTO request_messages VALUES ('R-1', 1);

INSERT INTO requests (id, status, sender, sender_quote, clarification, received_at, updated_at)
VALUES ('R-2', 'needs_clarification', 'Pine-7', 'Pine-7', 'How much water?',
        '2026-12-05T10:05:00Z', '2026-12-05T10:06:00Z');
INSERT INTO request_unclear_items VALUES ('R-2', 'water_l', 'and some water', 'How much water?');

INSERT INTO requests (id, status, sender, sender_quote, x_km, y_km, received_at, updated_at)
VALUES ('R-3', 'open', 'Oak-1', 'Oak-1', 1.0, 2.0, '2026-12-05T10:10:00Z', '2026-12-05T10:10:00Z');
INSERT INTO request_items VALUES ('R-3', 'water_l', 3, 'three liters');

INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, distance_km,
                     cargo_kg, status, approved_at, departed_at, expected_min, ended_at, outcome, report_source)
VALUES ('F-1', 'R-1', 'D-1', 'spool-10km', 3.25, 4.5, 5.5, 0.5, 'delivered', '2026-12-05T10:20:00Z',
        '2026-12-05T10:21:00Z', 12, '2026-12-05T10:31:00Z', 'delivered', 'simulator');
INSERT INTO flight_cargo VALUES ('F-1', 'bandage', 5, 5);
INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, distance_km,
                     cargo_kg, status, approved_at)
VALUES ('F-2', 'R-3', 'D-2', 'spool-10km', 1.0, 2.0, 2.2, 3.0, 'approved', '2026-12-05T10:30:00Z');
INSERT INTO flight_cargo (flight_id, sku, loaded) VALUES ('F-2', 'water_l', 3);

INSERT INTO events (type, request_id, flight_id, payload, at, prev_hash, hash) VALUES
 ('request_created', 'R-1', NULL, '{}', '2026-12-05T10:00:01Z', 'genesis', 'h1'),
 ('proposal_approved', 'R-1', 'F-1', '{"items": {"bandage": 5}}', '2026-12-05T10:20:00Z', 'h1', 'h2'),
 ('flight_report', 'R-1', 'F-1', '{"source": "simulator", "outcome": "delivered", "dropped": {"bandage": 5}}',
  '2026-12-05T10:31:00Z', 'h2', 'h3'),
 ('drone_unavailable', NULL, NULL, '{"drone_id": "D-1", "reason": "battery"}', '2026-12-05T10:32:00Z', 'h3', 'h4');
`;

let dir: string;
let dbPath: string;

function buildDb(path: string) {
  const db = new DatabaseSync(path);
  db.exec(FOREIGN_TABLES);
  db.exec(SCHEMA);
  db.exec(SEED);
  db.close();
}

beforeAll(() => {
  dir = mkdtempSync(join(tmpdir(), "bhl-sqlite-source-"));
  dbPath = join(dir, "bhl.db");
  buildDb(dbPath);
});

afterAll(() => {
  try {
    rmSync(dir, { recursive: true, force: true, maxRetries: 3 });
  } catch {
    // Windows may still hold a handle; the temp dir is disposable
  }
});

function snapshot() {
  const db = new DatabaseSync(dbPath, { readOnly: true });
  try {
    return readSnapshot(db);
  } finally {
    db.close();
  }
}

describe("readSnapshot", () => {
  it("maps requests: status, location, items and evidence", () => {
    const { requests } = snapshot();
    expect(requests.map((r) => [r.id, r.status])).toEqual([
      ["R-1", "open"],
      ["R-2", "needs_clarification"],
      ["R-3", "in_progress"],
    ]);

    const r1 = requests[0];
    expect(r1.sender).toBe("Birch-2");
    expect(r1.receivedAt).toBe("2026-12-05T10:00:00Z");
    expect(r1.location).toMatchObject({
      easting: 3,
      northing: 4,
      dx: 0.25,
      dy: 0.5,
      label: "near the tree line",
    });
    expect(r1.items.map((i) => [i.key, i.name, i.requested])).toEqual([
      ["bandage", "bandages", 5],
      ["water_l", "water", 2],
    ]);
    expect(r1.items[1].unit).toBe("L");
    expect(r1.message.text).toContain("five bandages");
    expect(r1.message.id).toBe("M-1");
    expect(r1.evidence.find((e) => e.field === "Bandages")?.quote).toBe("five bandages");
    expect(r1.evidence.find((e) => e.field === "Casualties")?.value).toBe("2");
    expect(r1.clarification).toBeUndefined();
  });

  it("maps a request without a location and its clarification", () => {
    const r2 = snapshot().requests[1];
    expect(r2.location).toBeNull();
    expect(r2.items).toEqual([]);
    expect(r2.receivedAt).toBe("2026-12-05T10:05:00Z");
    expect(r2.clarification).toEqual({
      missingField: "water",
      draftQuestion: "How much water?",
      draftedAt: "2026-12-05T10:06:00Z",
    });
    expect(r2.stateNote).toContain("How much water?");
    expect(r2.evidence.find((e) => e.field === "Location")?.value).toBe("Not stated");
  });

  it("maps flights: status, cargo, report due time", () => {
    const [f1, f2] = snapshot().flights;
    expect(f1).toMatchObject({
      id: "F-1",
      requestId: "R-1",
      status: "delivered",
      approvedAt: "2026-12-05T10:20:00Z",
      launchedAt: "2026-12-05T10:21:00Z",
      reportDueAt: "2026-12-05T10:33:00Z", // launched + 12 min
      reportedAt: "2026-12-05T10:31:00Z",
      loaded: { bandage: 5 },
      reported: { bandage: 5 },
    });
    expect(f1.reportText).toContain("delivered");

    expect(f2).toMatchObject({
      id: "F-2",
      status: "in_flight", // approved
      launchedAt: "2026-12-05T10:30:00Z", // not departed yet: approval time
      reportDueAt: "2026-12-05T10:30:00Z", // no expected_min yet
      reportedAt: null,
      reported: null,
      loaded: { water_l: 3 },
    });
  });

  it("maps events to audit kinds and keeps the hash chain", () => {
    const { audit } = snapshot();
    expect(audit.map((e) => [e.kind, e.prevHash, e.hash])).toEqual([
      ["request", "genesis", "h1"],
      ["decision", "h1", "h2"],
      ["report", "h2", "h3"],
      ["status", "h3", "h4"],
    ]);
    expect(audit[0].requestId).toBe("R-1");
    expect(audit[1].summary).toContain("F-1");
    expect(audit[1].summary).toContain("5 bandage");
    expect(audit[2].source).toBe("Flight simulator");
    expect(audit[3].requestId).toBe("");
    expect(audit[3].summary).toBe("Drone D-1 unavailable: battery.");
  });
});

describe("createSqliteSource", () => {
  it("returns an empty stale snapshot when the file is missing", async () => {
    const result = await createSqliteSource(join(dir, "missing.db")).load();
    expect(result.freshness.state).toBe("stale");
    expect(result.snapshot.requests).toEqual([]);
    expect(result.snapshot.flights).toEqual([]);
    expect(result.snapshot.audit).toEqual([]);
  });

  it("keeps the last good snapshot as stale when a later load fails", async () => {
    const path = join(dir, "second.db");
    buildDb(path);
    const source = createSqliteSource(path);

    const first = await source.load();
    expect(first.freshness).toEqual({ state: "fresh" });
    expect(first.snapshot.requests).toHaveLength(3);

    renameSync(path, `${path}.gone`);
    const second = await source.load();
    expect(second.freshness.state).toBe("stale");
    expect(second.snapshot).toBe(first.snapshot);
  });
});

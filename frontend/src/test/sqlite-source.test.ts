import { mkdtempSync, readFileSync, renameSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

import { afterAll, beforeAll, describe, expect, it } from "vitest";

import { FLIGHT_STATUS_LABEL, attentionFor, itemBreakdown } from "@/monitor/derive";
import { createSqliteSource, readOpenProposals, readSnapshot } from "@/monitor/sqlite-source";

const SCHEMA = readFileSync(resolve(__dirname, "../../../data/store/store/schema.sql"), "utf8");

// Minimal versions of the tables owned by the KB loader and intake (see the contracts).
const FOREIGN_TABLES = `
CREATE TABLE items (sku TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL);
CREATE TABLE drone_types (type_id TEXT PRIMARY KEY);
CREATE TABLE spool_types (type_id TEXT PRIMARY KEY);
CREATE TABLE inbox (id INTEGER PRIMARY KEY, text TEXT NOT NULL, received_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
                    error TEXT);
CREATE TABLE kb_params (key TEXT PRIMARY KEY, value_num REAL, value_text TEXT);
`;

const SEED = `
INSERT INTO items VALUES ('bandage', 'Bandage', 'pcs'), ('water_l', 'Water', 'l');
INSERT INTO drone_types VALUES ('quad');
INSERT INTO spool_types VALUES ('spool-10km');
INSERT INTO fleet (drone_id, type_id) VALUES ('D-1', 'quad'), ('D-2', 'quad');
INSERT INTO kb_params VALUES ('post_x_km', 0.5, NULL), ('post_y_km', -1, NULL);
INSERT INTO landmarks VALUES ('tree_line', 4.2, 6.1, NULL), ('water_tower', -2.0, 3.5, 'tall');
INSERT INTO inbox VALUES (1, 'Birch-2: need five bandages near the tree line', '2026-12-05T10:00:00Z', 'done', 1, NULL);
INSERT INTO inbox VALUES (2, 'Birch-2: make that seven bandages', '2026-12-05T10:08:00Z', 'done', 1, NULL);
INSERT INTO inbox VALUES (3, 'unread one', '2026-12-05T10:40:00Z', 'pending', 0, NULL);
INSERT INTO inbox VALUES (4, 'unread two', '2026-12-05T10:41:00Z', 'pending', 2, 'ollama down');
INSERT INTO inbox VALUES (5, 'garbled', '2026-12-05T10:42:00Z', 'failed', 5, 'bad extraction');

INSERT INTO requests (id, status, sender, sender_quote, x_km, y_km, location_note, casualties,
                      casualties_quote, received_at, updated_at)
VALUES ('R-1', 'open', 'Birch-2', 'Birch-2', 3.25, 4.5, 'near the tree line', 2, 'two wounded',
        '2026-12-05T10:00:00Z', '2026-12-05T10:00:00Z');
INSERT INTO request_items VALUES ('R-1', 'bandage', 5, 'five bandages'), ('R-1', 'water_l', 2, 'two liters');
INSERT INTO request_messages VALUES ('R-1', 1), ('R-1', 2);

INSERT INTO requests (id, status, sender, sender_quote, clarification, received_at, updated_at)
VALUES ('R-2', 'needs_clarification', 'Pine-7', 'Pine-7', 'How much water?',
        '2026-12-05T10:05:00Z', '2026-12-05T10:06:00Z');
INSERT INTO request_unclear_items VALUES ('R-2', 'water_l', 'and some water', 'How much water?'),
  ('R-2', 'bandage', 'some bandages', 'How many bandages?');

INSERT INTO requests (id, status, sender, sender_quote, x_km, y_km, received_at, updated_at)
VALUES ('R-3', 'open', 'Oak-1', 'Oak-1', 1.0, 2.0, '2026-12-05T10:10:00Z', '2026-12-05T10:10:00Z');
INSERT INTO request_items VALUES ('R-3', 'water_l', 3, 'three liters');
UPDATE requests SET held_at = '2026-12-05T10:15:00Z', held_reason = 'weather' WHERE id = 'R-3';

INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, distance_km,
                     cargo_kg, status, approved_at, departed_at, expected_min, ended_at, outcome, report_source)
VALUES ('F-1', 'R-1', 'D-1', 'spool-10km', 3.25, 4.5, 5.5, 0.5, 'delivered', '2026-12-05T10:20:00Z',
        '2026-12-05T10:21:00Z', 12, '2026-12-05T10:31:00Z', 'delivered', 'simulator');
INSERT INTO flight_cargo VALUES ('F-1', 'bandage', 5, 5);
INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, distance_km,
                     cargo_kg, status, approved_at)
VALUES ('F-2', 'R-3', 'D-2', 'spool-10km', 1.0, 2.0, 2.2, 3.0, 'approved', '2026-12-05T10:30:00Z');
INSERT INTO flight_cargo (flight_id, sku, loaded) VALUES ('F-2', 'water_l', 3);

INSERT INTO requests (id, status, sender, sender_quote, x_km, y_km, location_note, received_at, updated_at)
VALUES ('R-4', 'open', 'Elm-2', 'Elm-2', -2.0, 3.5, 'water tower', '2026-12-05T10:12:00Z', '2026-12-05T10:12:00Z');
INSERT INTO request_items VALUES ('R-4', 'bandage', 4, 'four bandages');
INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, distance_km,
                     cargo_kg, status, approved_at, departed_at, ended_at, outcome, cause, report_source)
VALUES ('F-3', 'R-4', 'D-1', 'spool-10km', -2.0, 3.5, 4.0, 0.4, 'lost', '2026-12-05T10:35:00Z',
        '2026-12-05T10:36:00Z', '2026-12-05T10:50:00Z', 'lost', 'fiber_break', 'simulator');
INSERT INTO flight_cargo VALUES ('F-3', 'bandage', 4, 0);

INSERT INTO requests (id, status, sender, sender_quote, x_km, y_km, received_at, updated_at)
VALUES ('R-5', 'open', 'Ash-1', 'Ash-1', 1.5, 1.5, '2026-12-05T10:13:00Z', '2026-12-05T10:13:00Z');
INSERT INTO request_items VALUES ('R-5', 'bandage', 3, 'three bandages');
INSERT INTO flights (flight_id, request_id, drone_id, spool_type_id, dest_x_km, dest_y_km, distance_km,
                     cargo_kg, status, approved_at, ended_at, outcome, report_source)
VALUES ('F-4', 'R-5', 'D-2', 'spool-10km', 1.5, 1.5, 2.1, 0.3, 'returned', '2026-12-05T10:37:00Z',
        '2026-12-05T10:52:00Z', 'returned', 'operator');
INSERT INTO flight_cargo VALUES ('F-4', 'bandage', 3, 0);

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
      ["R-4", "open"],
      ["R-5", "open"],
    ]);

    const r1 = requests[0];
    expect(r1.sender).toBe("Birch-2");
    expect(r1.receivedAt).toBe("2026-12-05T10:00:00Z");
    expect(r1.location).toEqual({
      xKm: 3.25,
      yKm: 4.5,
      label: "near the tree line",
      source: null,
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
    expect(r2.unclearItems.map((u) => [u.key, u.quote, u.question])).toEqual([
      ["water_l", "and some water", "How much water?"],
      ["bandage", "some bandages", "How many bandages?"],
    ]);
    expect(r2.unclearItems[0]).toMatchObject({ name: "water", unit: "L" });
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
      droneId: "D-1",
      destination: { xKm: 3.25, yKm: 4.5 },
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
      status: "approved", // not launched yet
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

describe("readSnapshot: review of #60", () => {
  it("keeps negative store km and exposes the post and landmarks", () => {
    const snap = snapshot();
    expect(snap.requests[3].location).toMatchObject({ xKm: -2, yKm: 3.5, label: "water tower" });
    expect(snap.map.post).toEqual({ xKm: 0.5, yKm: -1 });
    expect(snap.map.landmarks).toEqual([
      { name: "tree_line", xKm: 4.2, yKm: 6.1, note: null },
      { name: "water_tower", xKm: -2, yKm: 3.5, note: "tall" },
    ]);
  });

  it("keeps approved and returned flights distinct", () => {
    const { flights } = snapshot();
    expect(Object.fromEntries(flights.map((f) => [f.id, f.status]))).toEqual({
      "F-1": "delivered",
      "F-2": "approved",
      "F-3": "lost",
      "F-4": "returned",
    });
    expect(flights.find((f) => f.id === "F-4")?.reported).toBeNull();
    expect(FLIGHT_STATUS_LABEL.returned).not.toBe(FLIGHT_STATUS_LABEL.delivered);
    expect(FLIGHT_STATUS_LABEL.approved).not.toBe(FLIGHT_STATUS_LABEL.in_flight);
  });

  it("raises attention for lost and returned flights", () => {
    const { requests, flights } = snapshot();
    expect(attentionFor(requests[3], flights)).toBe("lost");
    expect(attentionFor(requests[4], flights)).toBe("returned");
    expect(attentionFor(requests[0], flights)).toBeNull();
    expect(attentionFor(requests[2], flights)).toBeNull(); // an approved flight is live
  });

  it("reads needs from v_item_needs", () => {
    const { requests, flights } = snapshot();
    expect(requests[0].needs).toEqual([
      { key: "bandage", requested: 5, delivered: 5, inFlight: 0, confirmedNeed: 0, plannedNeed: 0 },
      { key: "water_l", requested: 2, delivered: 0, inFlight: 0, confirmedNeed: 2, plannedNeed: 2 },
    ]);
    // R-3: 3 litres loaded on an approved flight count as in flight.
    expect(itemBreakdown(requests[2], flights)[0]).toMatchObject({
      delivered: 0,
      inFlight: 3,
      needed: 0,
      confirmedNeed: 3,
    });
    // R-4: the lost flight's load is needed again.
    expect(itemBreakdown(requests[3], flights)[0]).toMatchObject({ inFlight: 0, needed: 4 });
  });

  it("exposes every message of a request in order", () => {
    const [r1, r2] = snapshot().requests;
    expect(r1.messages.map((m) => [m.id, m.text])).toEqual([
      ["M-1", "Birch-2: need five bandages near the tree line"],
      ["M-2", "Birch-2: make that seven bandages"],
    ]);
    expect(r1.message).toEqual(r1.messages[0]);
    expect(r2.messages).toEqual([]);
    expect(r2.message.id).toBe("");
  });

  it("marks held requests as a state of their own", () => {
    const { requests } = snapshot();
    expect(requests.map((r) => r.held)).toEqual([false, false, true, false, false]);
    expect(requests[2]).toMatchObject({ status: "in_progress", heldReason: "weather" });
    expect(requests[0].heldReason).toBeNull();
  });

  it("exposes the inbox backlog", () => {
    const { inbox, failedInbox } = snapshot();
    expect(inbox.pendingCount).toBe(2);
    expect(inbox.failedCount).toBe(1);
    expect(inbox.pending.map((r) => [r.id, r.attempts, r.error])).toEqual([
      [3, 0, null],
      [4, 2, "ollama down"],
    ]);
    expect(inbox.failed[0]).toMatchObject({ id: 5, error: "bad extraction" });
    expect(failedInbox?.messages).toHaveLength(1);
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
    expect(first.snapshot.requests).toHaveLength(5);

    renameSync(path, `${path}.gone`);
    const second = await source.load();
    expect(second.freshness.state).toBe("stale");
    expect(second.snapshot).toBe(first.snapshot);
  });
});

describe("open proposals", () => {
  const checks = [
    { check: "weight", ok: true, used: 2.38, limit: 3.0, unit: "kg" },
    { check: "battery", ok: true, used: 14.8, limit: 19.2, unit: "km" },
    { check: "fiber", ok: false, used: 11.0, limit: 10.0, unit: "km" },
    { check: "stock", ok: false, short: { bandage: 2 } },
    { check: "need", ok: false, over: { water_l: 1 } },
    { check: "drone", ok: true, status: "ready" },
    { check: "request", ok: true, state: "open", held: false },
  ];
  const proposal = (round: string, attempt: number, drone: string) =>
    JSON.stringify({
      round_id: round,
      attempt,
      proposal: {
        request_id: "R-1",
        drone_id: drone,
        spool_type_id: "spool-10km",
        items: { bandage: 5 },
      },
      score: { total: 127.5, terms: [] },
      distance_km: 7.4,
      cargo_kg: 1.48,
      checks,
      card: "NEXT DELIVERY",
    });

  it("returns only the newest proposal of a round that is still open", () => {
    const path = join(dir, "proposals.db");
    const db = new DatabaseSync(path);
    db.exec(FOREIGN_TABLES);
    db.exec(SCHEMA);
    const insert = db.prepare(
      "INSERT INTO events (type, request_id, payload, at, prev_hash, hash) VALUES (?, ?, ?, ?, 'p', ?)",
    );
    const rows: [string, string | null, string, string][] = [
      ["round_started", null, '{"round_id": "A"}', "2026-12-05T11:00:00Z"],
      ["proposal_made", "R-1", proposal("A", 1, "D-1"), "2026-12-05T11:00:01Z"],
      ["proposal_rejected", "R-1", '{"round_id": "A", "attempt": 1}', "2026-12-05T11:00:05Z"],
      ["proposal_made", "R-1", proposal("A", 2, "D-2"), "2026-12-05T11:00:09Z"],
      ["round_started", null, '{"round_id": "B"}', "2026-12-05T11:01:00Z"],
      ["proposal_made", "R-1", proposal("B", 1, "D-1"), "2026-12-05T11:01:01Z"],
      ["round_ended", null, '{"round_id": "B", "state": "cancelled"}', "2026-12-05T11:01:30Z"],
    ];
    rows.forEach(([type, rid, payload, at], i) => insert.run(type, rid, payload, at, `h${i}`));
    db.close();

    const ro = new DatabaseSync(path, { readOnly: true });
    let proposals;
    try {
      proposals = readSnapshot(ro).proposals;
    } finally {
      ro.close();
    }
    expect(proposals).toHaveLength(1);
    const p = proposals[0];
    expect(p).toMatchObject({
      id: 4,
      requestId: "R-1",
      at: "2026-12-05T11:00:09Z",
      roundId: "A",
      attempt: 2,
      droneId: "D-2",
      spoolTypeId: "spool-10km",
      items: { bandage: 5 },
      scoreTotal: 127.5,
      distanceKm: 7.4,
      cargoKg: 1.48,
      card: "NEXT DELIVERY",
    });
    expect(p.checks.map((c) => [c.check, c.ok, c.detail])).toEqual([
      ["weight", true, "2.38 / 3 kg"],
      ["battery", true, "14.8 / 19.2 km"],
      ["fiber", false, "11 / 10 km"],
      ["stock", false, "short: bandage 2"],
      ["need", false, "over: water_l 1"],
      ["drone", true, "ready"],
      ["request", true, "open"],
    ]);
  });

  it("is empty for a store without events", () => {
    const db = new DatabaseSync(":memory:");
    expect(readOpenProposals(db)).toEqual([]);
    db.close();
  });
});

describe("fleet and spools", () => {
  it("reads drone status and spools on hand (initial minus flights)", () => {
    const path = join(dir, "fleet.db");
    const db = new DatabaseSync(path);
    db.exec(FOREIGN_TABLES);
    db.exec(SCHEMA);
    db.exec(SEED);
    db.exec("INSERT INTO spool_types VALUES ('spool-15km')");
    db.exec("INSERT INTO spools VALUES ('spool-10km', 6), ('spool-15km', 3)");
    db.exec("UPDATE fleet SET status = 'maintenance' WHERE drone_id = 'D-2'");
    db.close();

    const ro = new DatabaseSync(path, { readOnly: true });
    try {
      const snap = readSnapshot(ro);
      expect(snap.fleet).toEqual([
        { droneId: "D-1", status: "ready" },
        { droneId: "D-2", status: "maintenance" },
      ]);
      expect(snap.spools).toEqual([
        { spoolTypeId: "spool-10km", onHand: 2 },
        { spoolTypeId: "spool-15km", onHand: 3 },
      ]);
    } finally {
      ro.close();
    }
  });

  it("falls back to empty lists without the fleet table and spool view", () => {
    const db = new DatabaseSync(":memory:");
    db.exec(FOREIGN_TABLES);
    db.exec(SCHEMA);
    db.exec("DROP VIEW v_spools; DROP VIEW v_flights_live; DROP TABLE fleet;");
    db.exec(
      "CREATE VIEW v_flights_live AS SELECT f.*, '' AS sender, '' AS drone_type, '{}' AS cargo FROM flights f",
    );
    const snap = readSnapshot(db);
    expect(snap.fleet).toEqual([]);
    expect(snap.spools).toEqual([]);
    db.close();
  });
});

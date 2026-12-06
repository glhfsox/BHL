// @vitest-environment node
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

import type { Snapshot } from "../lib/api";
import { handleApi, statusFor } from "../../server/handlers";
import { REPO_ROOT } from "../../server/paths";

let dir = "";
let db = "";
const env = () => ({ ...process.env, BHL_DB_PATH: db, PYTHONUTF8: "1" });
const storeDir = resolve(REPO_ROOT, "data/store");

beforeAll(() => {
  dir = mkdtempSync(join(tmpdir(), "bhl-op-"));
  db = join(dir, "bhl.db");
  execFileSync("python3", [resolve(REPO_ROOT, "data/kb/load_kb.py")], { env: env(), cwd: REPO_ROOT });
  execFileSync("python3", ["-m", "store", "init", "--seed", "seed/demo.json"], { env: env(), cwd: storeDir });
  execFileSync(
    "python3",
    ["-c", `import store
store.save_request(store.connect(), {"id": "R-1", "status": "open", "sender": "Birch-2", "x_km": 4.2, "y_km": 6.1,
    "casualties": 2, "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}]})`],
    { env: env(), cwd: storeDir },
  );
}, 60_000);

afterAll(() => rmSync(dir, { recursive: true, force: true }));

const post = (path: string, body: unknown, headers: Record<string, string> = {}) =>
  new Request(`http://localhost:5174${path}`, {
    method: "POST",
    headers: { origin: "http://localhost:5174", "content-type": "application/json", ...headers },
    body: JSON.stringify(body),
  });

describe("GET /api/snapshot", () => {
  it("maps the store", async () => {
    const res = (await handleApi(new Request("http://localhost:5174/api/snapshot"), db))!;
    expect(res.status).toBe(200);
    const snap = (await res.json()) as Snapshot;
    expect(snap.source).toBe("store");
    expect(snap.requests).toHaveLength(1);
    const r = snap.requests[0]!;
    expect(r).toMatchObject({ id: "R-1", sender: "Birch-2", state: "open", urgency: "life_saving", casualties: 2 });
    expect(r.place).toMatchObject({ x: 4.2, y: 6.1 });
    expect(r.needs[0]).toMatchObject({ sku: "tourniquet", requested: 6, delivered: 0, inFlight: 0, stillNeeded: 6 });
    expect(snap.catalog.map((c) => c.sku)).toContain("tourniquet");
    expect(snap.drones.length).toBeGreaterThan(0);
    expect(snap.spoolTypes.map((s) => s.lengthKm)).toContain(10);
    expect(snap.proposals).toEqual([]);
  });

  it("503 when the file is missing", async () => {
    const res = (await handleApi(new Request("http://localhost:5174/api/snapshot"), join(dir, "nope.db")))!;
    expect(res.status).toBe(503);
    expect(await res.json()).toEqual({ error: "store_unavailable" });
  });

  it("ignores other paths", async () => {
    expect(await handleApi(new Request("http://localhost:5174/other"), db)).toBeNull();
  });
});

describe("POST checks", () => {
  it("405 for GET", async () => {
    const res = (await handleApi(new Request("http://localhost:5174/api/decide"), db))!;
    expect(res.status).toBe(405);
  });
  it("403 for a foreign origin or host", async () => {
    expect((await handleApi(post("/api/decide", {}, { origin: "http://evil.example" }), db))!.status).toBe(403);
    const remote = new Request("http://example.com/api/decide", {
      method: "POST",
      headers: { origin: "http://example.com", "content-type": "application/json" },
      body: "{}",
    });
    expect((await handleApi(remote, db))!.status).toBe(403);
  });
  it("415 without JSON", async () => {
    const res = (await handleApi(post("/api/decide", {}, { "content-type": "text/plain" }), db))!;
    expect(res.status).toBe(415);
  });
});

describe("store calls", () => {
  it("decide: unknown proposal is 404", async () => {
    const res = (await handleApi(post("/api/decide", { proposal_id: 99999, decision: "skip" }), db))!;
    expect(res.status).toBe(404);
    expect((await res.json()).error).toBe("unknown_proposal");
  });
  it("decide: bad decision is 422", async () => {
    const res = (await handleApi(post("/api/decide", { proposal_id: 1, decision: "fly" }), db))!;
    expect(res.status).toBe(422);
  });
  it("edit-request: edits quantity, then the snapshot shows it", async () => {
    const res = (await handleApi(
      post("/api/edit-request", { action: "edit", request_id: "R-1", changes: { items: [{ sku: "tourniquet", quantity: 4 }] }, reason_text: "test" }),
      db,
    ))!;
    expect(res.status).toBe(200);
    const snap = (await (await handleApi(new Request("http://localhost:5174/api/snapshot"), db))!.json()) as Snapshot;
    expect(snap.requests[0]!.needs[0]!.requested).toBe(4);
  });
  it("edit-request: unknown request is 404, bad action 422", async () => {
    const a = (await handleApi(post("/api/edit-request", { action: "cancel", request_id: "R-99", reason_text: "x" }), db))!;
    expect(a.status).toBe(404);
    const b = (await handleApi(post("/api/edit-request", { action: "dance", request_id: "R-1" }), db))!;
    expect(b.status).toBe(422);
  });
});

describe("statusFor", () => {
  it("maps codes", () => {
    expect(statusFor({ ok: true })).toBe(200);
    expect(statusFor({ error: "already_decided" })).toBe(409);
    expect(statusFor({ error: "below_sent" })).toBe(409);
    expect(statusFor({ error: "item_twice" })).toBe(422);
    expect(statusFor({ error: "store_unavailable" })).toBe(503);
  });
});

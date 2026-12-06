// @vitest-environment node
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

import type { Snapshot } from "../lib/api";
import { venvPython } from "../../server/agent";
import { handleApi } from "../../server/handlers";
import { REPO_ROOT } from "../../server/paths";

const haveAgent = existsSync(venvPython());
let dir = "";
let db = "";
const env = () => ({ ...process.env, BHL_DB_PATH: db, PYTHONUTF8: "1" });
const storeDir = resolve(REPO_ROOT, "data/store");
const py = (code: string) => execFileSync("python3", ["-c", code], { env: env(), cwd: storeDir });

beforeAll(() => {
  dir = mkdtempSync(join(tmpdir(), "bhl-op-agent-"));
  db = join(dir, "bhl.db");
  execFileSync("python3", [resolve(REPO_ROOT, "data/kb/load_kb.py")], { env: env(), cwd: REPO_ROOT });
  execFileSync("python3", ["-m", "store", "init", "--seed", "seed/demo.json"], { env: env(), cwd: storeDir });
  py(`import store
c = store.connect()
store.save_request(c, {"id": "R-1", "status": "open", "sender": "Birch-2", "x_km": 4.2, "y_km": 6.1,
    "casualties": 2, "items": [{"sku": "tourniquet", "requested": 6, "quote": "six tourniquets"}]})
for i, text in ((901, "garbled one"), (902, "garbled two")):
    c.execute("INSERT INTO inbox (id, text, received_at, status, error) VALUES (?, ?, '2026-12-06T10:00:0' || ? || 'Z', 'failed', 'no place')", (i, text, i - 900))
c.commit()`);
}, 60_000);

afterAll(() => rmSync(dir, { recursive: true, force: true }));

const post = (path: string, body: unknown) =>
  new Request(`http://localhost:5174${path}`, {
    method: "POST",
    headers: { origin: "http://localhost:5174", "content-type": "application/json" },
    body: JSON.stringify(body),
  });
const call = async (path: string, body: unknown) => {
  const res = (await handleApi(post(path, body), db))!;
  return { status: res.status, body: (await res.json()) as Record<string, unknown> };
};
const snapshot = async () =>
  (await (await handleApi(new Request("http://localhost:5174/api/snapshot"), db))!.json()) as Snapshot;

describe("failed inbox", () => {
  it("snapshot lists failed rows oldest first", async () => {
    const snap = await snapshot();
    expect(snap.failedInbox.map((r) => r.id)).toEqual([901, 902]);
    expect(snap.failedInbox[0]).toMatchObject({ text: "garbled one", error: "no place", receivedAt: "2026-12-06T10:00:01Z" });
    expect(snap.agent).toEqual({ roundRunning: false, lastOutput: [] });
  });

  it("recover-inbox: refuses a bad body and a stale row, then saves", async () => {
    const bad = await call("/api/recover-inbox", { inboxId: 901, target: "new", sender: "Fir-1", items: [] });
    expect(bad.status).toBe(422);
    expect(bad.body.error).toBe("bad_items");
    expect((await call("/api/recover-inbox", { inboxId: 999, target: "new", sender: "x", items: [{ sku: "bandage", quantity: 1 }] })).status).toBe(404);
    const ok = await call("/api/recover-inbox", {
      inboxId: 901, target: "new", sender: "Fir-1", place: { x_km: 1.5, y_km: 2 }, items: [{ sku: "bandage", quantity: 3 }],
    });
    expect(ok.status).toBe(200);
    expect(ok.body).toMatchObject({ requestId: "R-2", request_id: "R-2" });
    const again = await call("/api/recover-inbox", { inboxId: 901, target: "new", sender: "Fir-1", items: [{ sku: "bandage", quantity: 3 }] });
    expect(again.status).toBe(409);
    expect(again.body.error).toBe("inbox_not_failed");
    const snap = await snapshot();
    expect(snap.failedInbox.map((r) => r.id)).toEqual([902]);
    expect(snap.requests.map((r) => r.id)).toContain("R-2");
  });
});

describe("POST /api/agent", () => {
  it("rejects bad commands and arguments", async () => {
    for (const body of [
      {}, { command: "dance" }, { command: "release", request_id: "R-1; rm -rf" },
      { command: "outcome", flight_id: "F-1", outcome: "exploded" }, { command: "drone", drone_id: "--help", status: "ready" },
      { command: "hold", request_id: "R-1", reason_text: "a\nb" },
    ]) {
      const res = await call("/api/agent", body);
      expect(res.status, JSON.stringify(body)).toBe(422);
      expect(res.body.error).toBe("bad_command");
    }
  });

  it("hold, then release through run-cli", async () => {
    expect((await call("/api/agent", { command: "hold", request_id: "R-99", reason_text: "x" })).status).toBe(404);
    const held = await call("/api/agent", { command: "hold", request_id: "R-1", reason_text: "road mined" });
    expect(held.status).toBe(200);
    expect((await snapshot()).requests.find((r) => r.id === "R-1")!.held).toBe("operator: road mined");
    const twice = await call("/api/agent", { command: "hold", request_id: "R-1", reason_text: "again" });
    expect(twice.status).toBe(409);
    expect(twice.body.error).toBe("refused");
    if (!haveAgent) return;
    const rel = await call("/api/agent", { command: "release", request_id: "R-1" });
    expect(rel.status).toBe(200);
    expect(rel.body).toMatchObject({ ok: true, text: "R-1 is back in the queue." });
  });

  it.skipIf(!haveAgent)("release of an unknown request is refused; drone maintenance then ready", async () => {
    const unknown = await call("/api/agent", { command: "release", request_id: "R-77" });
    expect(unknown.status).toBe(409);
    expect(unknown.body).toMatchObject({ ok: false, error: "refused" });
    const m = await call("/api/agent", { command: "drone", drone_id: "D-3", status: "maintenance", reason: "rotor" });
    expect(m.body).toMatchObject({ ok: true, text: "D-3 is now maintenance." });
    expect((await snapshot()).drones.find((d) => d.id === "D-3")!.status).toBe("maintenance");
    const r = await call("/api/agent", { command: "drone", drone_id: "D-3", status: "ready" });
    expect(r.body).toMatchObject({ ok: true, text: "D-3 is now ready." });
  }, 60_000);

  it.skipIf(!haveAgent)("next starts a round, one at a time; a decision from the UI ends it", async () => {
    const snap0 = await snapshot();
    const script = join(dir, "script.json");
    writeFileSync(script, JSON.stringify([{
      request_id: "R-1", drone_id: "D-1", spool_type_id: snap0.spoolTypes[0]!.id, items: { tourniquet: 2 },
    }]));
    process.env["DISPATCH_SCRIPT"] = script;
    try {
      const started = await call("/api/agent", { command: "next" });
      expect(started).toMatchObject({ status: 200, body: { ok: true, text: "started" } });
      expect((await snapshot()).agent.roundRunning).toBe(true);
      expect((await call("/api/agent", { command: "next" })).status).toBe(409);

      let proposal: Snapshot["proposals"][number] | undefined;
      for (let i = 0; i < 100 && !proposal; i++) {
        proposal = (await snapshot()).proposals[0];
        if (!proposal) await new Promise((r) => setTimeout(r, 300));
      }
      expect(proposal, "proposal_made appears").toBeDefined();
      const decided = await call("/api/decide", { proposal_id: proposal!.id, decision: "skip" });
      expect(decided.status).toBe(200);

      let snap = await snapshot();
      for (let i = 0; i < 60 && snap.agent.roundRunning; i++) {
        await new Promise((r) => setTimeout(r, 500));
        snap = await snapshot();
      }
      expect(snap.agent.roundRunning).toBe(false);
      expect(snap.agent.lastOutput.length).toBeGreaterThan(0);
    } finally {
      delete process.env["DISPATCH_SCRIPT"];
    }
  }, 90_000);
});

import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { decideProposal } from "@/monitor/decide.server";
import { runStoreCli } from "@/monitor/store-cli.server";

vi.mock("@/monitor/store-cli.server", () => ({ runStoreCli: vi.fn() }));

const run = vi.mocked(runStoreCli);
const url = new URL("http://127.0.0.1:5188/api/decide");
const body = JSON.stringify({ proposal_id: 4, decision: "approve" });

function post(init: { origin?: string | null; type?: string; method?: string } = {}) {
  const headers: Record<string, string> = { "content-type": init.type ?? "application/json" };
  const origin = init.origin === undefined ? url.origin : init.origin;
  if (origin) headers.origin = origin;
  const method = init.method ?? "POST";
  return new Request(url, { method, headers, ...(method === "POST" ? { body } : {}) });
}

let dir: string;
beforeAll(() => {
  dir = mkdtempSync(join(tmpdir(), "bhl-decide-"));
  writeFileSync(join(dir, "bhl.db"), "");
});
afterAll(() => rmSync(dir, { recursive: true, force: true }));
beforeEach(() => {
  vi.stubEnv("BHL_DB_PATH", join(dir, "bhl.db"));
  vi.stubEnv("BHL_DASHBOARD_SOURCE", "");
  run.mockReset();
});
afterEach(() => vi.unstubAllEnvs());

describe("POST /api/decide", () => {
  it.each([
    [{ ok: true, flight_id: "F-7" }, 200],
    [{ ok: true }, 200],
    [{ error: "already_decided", message: "proposal_rejected via ide" }, 409],
    [{ error: "drone_not_ready", message: "D-1 is in_flight" }, 409],
    [{ error: "unknown_proposal", message: "99" }, 404],
    [{ error: "bad_decision", message: "'fly'" }, 422],
    [{ error: "bad_json" }, 422],
    [{ error: "store_unavailable", message: "database is locked" }, 503],
  ])("passes %j through with status %i", async (reply, status) => {
    run.mockResolvedValue(reply);
    const response = await decideProposal(post(), url);
    expect(response.status).toBe(status);
    expect(await response.json()).toEqual(reply);
    expect(run).toHaveBeenCalledWith("decide", body, join(dir, "bhl.db"));
  });

  it("answers 503 when the store process crashes", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    run.mockRejectedValue(new Error("boom"));
    const response = await decideProposal(post(), url);
    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({ error: "store_unavailable" });
  });

  it("answers 503 without a store file or in fixture mode", async () => {
    vi.stubEnv("BHL_DASHBOARD_SOURCE", "fixture");
    expect((await decideProposal(post(), url)).status).toBe(503);
    vi.stubEnv("BHL_DASHBOARD_SOURCE", "");
    vi.stubEnv("BHL_DB_PATH", join(dir, "missing.db"));
    expect((await decideProposal(post(), url)).status).toBe(503);
    expect(run).not.toHaveBeenCalled();
  });

  it("refuses a foreign origin, a GET and a non-JSON body", async () => {
    const foreign = await decideProposal(post({ origin: "http://evil.example" }), url);
    expect(foreign.status).toBe(403);
    expect(await foreign.json()).toEqual({ error: "local_only" });
    expect((await decideProposal(post({ origin: null }), url)).status).toBe(403);
    expect((await decideProposal(post({ method: "GET" }), url)).status).toBe(405);
    expect((await decideProposal(post({ type: "text/plain" }), url)).status).toBe(415);
    expect(run).not.toHaveBeenCalled();
  });
});

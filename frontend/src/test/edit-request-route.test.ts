import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { editRequest } from "@/monitor/edit-request.server";
import { runStoreCli } from "@/monitor/store-cli.server";

vi.mock("@/monitor/store-cli.server", () => ({ runStoreCli: vi.fn() }));

const run = vi.mocked(runStoreCli);
const url = new URL("http://127.0.0.1:5188/api/edit-request");
const body = JSON.stringify({
  action: "cancel",
  request_id: "R-7",
  reason_text: "duplicate of R-6",
});

function post(init: { origin?: string | null; type?: string; method?: string } = {}) {
  const headers: Record<string, string> = { "content-type": init.type ?? "application/json" };
  const origin = init.origin === undefined ? url.origin : init.origin;
  if (origin) headers.origin = origin;
  const method = init.method ?? "POST";
  return new Request(url, { method, headers, ...(method === "POST" ? { body } : {}) });
}

let dir: string;
beforeAll(() => {
  dir = mkdtempSync(join(tmpdir(), "bhl-edit-"));
  writeFileSync(join(dir, "bhl.db"), "");
});
afterAll(() => rmSync(dir, { recursive: true, force: true }));
beforeEach(() => {
  vi.stubEnv("BHL_DB_PATH", join(dir, "bhl.db"));
  vi.stubEnv("BHL_DASHBOARD_SOURCE", "");
  run.mockReset();
});
afterEach(() => vi.unstubAllEnvs());

describe("POST /api/edit-request", () => {
  it.each([
    [{ ok: true, request_id: "R-2", state: "open" }, 200],
    [{ error: "unknown_request", message: "R-99" }, 404],
    [{ error: "bad_items", message: "empty" }, 422],
    [{ error: "unknown_sku", message: "bandaj" }, 422],
    [{ error: "item_twice", message: "bandage" }, 422],
    [{ error: "bad_quantity", message: "0" }, 422],
    [{ error: "bad_location", message: "x" }, 422],
    [{ error: "bad_casualties", message: "-1" }, 422],
    [{ error: "same_request", message: "R-1" }, 422],
    [{ error: "bad_reason", message: "empty" }, 422],
    [{ error: "bad_action", message: "fly" }, 422],
    [{ error: "bad_json" }, 422],
    [{ error: "request_closed", message: "R-2 is closed" }, 409],
    [{ error: "below_sent", message: "tourniquet: 2 < 4 sent" }, 409],
    [{ error: "merge_in_flight", message: "F-3" }, 409],
    [{ error: "cancel_in_flight", message: "F-3" }, 409],
    [{ error: "store_unavailable", message: "database is locked" }, 503],
  ])("passes %j through with status %i", async (reply, status) => {
    run.mockResolvedValue(reply);
    const response = await editRequest(post(), url);
    expect(response.status).toBe(status);
    expect(await response.json()).toEqual(reply);
    expect(run).toHaveBeenCalledWith("edit-request", body, join(dir, "bhl.db"));
  });

  it("answers 503 when the store process crashes", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    run.mockRejectedValue(new Error("boom"));
    const response = await editRequest(post(), url);
    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({ error: "store_unavailable" });
  });

  it("answers 503 without a store file or in fixture mode", async () => {
    vi.stubEnv("BHL_DASHBOARD_SOURCE", "fixture");
    expect((await editRequest(post(), url)).status).toBe(503);
    vi.stubEnv("BHL_DASHBOARD_SOURCE", "");
    vi.stubEnv("BHL_DB_PATH", join(dir, "missing.db"));
    expect((await editRequest(post(), url)).status).toBe(503);
    expect(run).not.toHaveBeenCalled();
  });

  it("refuses a foreign origin, a GET and a non-JSON body", async () => {
    const foreign = await editRequest(post({ origin: "http://evil.example" }), url);
    expect(foreign.status).toBe(403);
    expect(await foreign.json()).toEqual({ error: "local_only" });
    expect((await editRequest(post({ origin: null }), url)).status).toBe(403);
    expect((await editRequest(post({ method: "GET" }), url)).status).toBe(405);
    expect((await editRequest(post({ type: "text/plain" }), url)).status).toBe(415);
    expect(run).not.toHaveBeenCalled();
  });
});

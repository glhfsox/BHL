// @vitest-environment node
import { describe, expect, it } from "vitest";

import { handleDev } from "@/dev/dev-api.server";

const ORIGIN = "http://localhost:5199";

function call(
  path: string,
  init: { method?: string; body?: unknown; origin?: string | null; host?: string } = {},
) {
  const url = new URL(`${init.host ?? ORIGIN}/api/dev/${path}`);
  const headers = new Headers({ "content-type": "application/json" });
  if (init.origin !== null) headers.set("origin", init.origin ?? url.origin);
  const request = new Request(url, {
    method: init.method ?? "POST",
    headers,
    body: init.method === "GET" ? undefined : JSON.stringify(init.body ?? {}),
  });
  return handleDev(request, url);
}

describe("/api/dev pipeline", () => {
  it("rejects cross-origin and non-local callers", async () => {
    expect((await call("services", { method: "GET", origin: "http://evil.example" })).status).toBe(
      403,
    );
    expect((await call("services", { method: "GET", origin: null })).status).toBe(403);
    expect(
      (await call("services", { method: "GET", host: "http://192.168.1.5:5199" })).status,
    ).toBe(403);
    expect(
      (await call("inbox", { body: { text: "x" }, origin: "http://evil.example" })).status,
    ).toBe(403);
  });

  it("treats services as GET only through the POST guard", async () => {
    const response = await call("services", { method: "GET" });
    expect(response.status).toBe(200);
    const data = (await response.json()) as { services: { name: string }[]; db: object };
    expect(data.services.map((s) => s.name)).toEqual(["intake", "generator", "simulator"]);
    expect(data.db).toHaveProperty("exists");
    expect((await call("services", { body: {} })).status).toBe(404);
  });

  it("answers 400 to a bad inbox body", async () => {
    for (const body of [
      {},
      { text: "" },
      { text: "   " },
      { text: "a".repeat(1001) },
      { text: 3 },
      { burst: 0 },
      { burst: 51 },
      { burst: 1.5 },
      { text: "x", burst: 2 },
    ]) {
      expect((await call("inbox", { body })).status, JSON.stringify(body).slice(0, 40)).toBe(400);
    }
  });

  it("answers 404 to unknown paths and services", async () => {
    expect((await call("nope")).status).toBe(404);
    expect((await call("services/nope/start")).status).toBe(404);
    expect((await call("services/intake/restart")).status).toBe(404);
  });

  it("answers 400 to bad start options", async () => {
    expect((await call("services/simulator/start", { body: { speed: "fast" } })).status).toBe(400);
    expect((await call("services/generator/start", { body: { pace: -1 } })).status).toBe(400);
  });
});

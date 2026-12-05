import { execFile } from "node:child_process";
import { resolve } from "node:path";

import { dbFileExists, repoRoot, resolveDbPath } from "./sqlite-source";

interface StoreReply {
  requestId?: string;
  error?: string;
  message?: string;
}

function runStore(payload: string, dbPath: string): Promise<StoreReply> {
  return new Promise((resolveReply, reject) => {
    const child = execFile(
      process.platform === "win32" ? "python" : "python3",
      ["-m", "store", "recover-inbox"],
      {
        cwd: resolve(repoRoot(), "data/store"),
        env: { ...process.env, BHL_DB_PATH: dbPath, PYTHONUTF8: "1" },
        timeout: 10_000,
      },
      (error, stdout) => {
        if (error) {
          reject(error);
          return;
        }
        try {
          resolveReply(JSON.parse(stdout) as StoreReply);
        } catch (parseError) {
          reject(parseError);
        }
      },
    );
    child.stdin?.on("error", reject);
    child.stdin?.end(payload, "utf8");
  });
}

export async function recoverInbox(request: Request, url: URL): Promise<Response> {
  if (request.method !== "POST") {
    return new Response(null, { status: 405, headers: { Allow: "POST" } });
  }
  if (
    !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) ||
    request.headers.get("origin") !== url.origin
  ) {
    return Response.json({ error: "local_only" }, { status: 403 });
  }
  if (request.headers.get("content-type")?.split(";", 1)[0]?.trim() !== "application/json") {
    return Response.json({ error: "expected_json" }, { status: 415 });
  }
  const dbPath = resolveDbPath();
  if (process.env["BHL_DASHBOARD_SOURCE"] === "fixture" || !dbFileExists(dbPath)) {
    return Response.json({ error: "store_unavailable" }, { status: 503 });
  }
  try {
    const result = await runStore(await request.text(), dbPath);
    if (result.requestId) return Response.json(result);
    if (result.error === "inbox_not_failed" || result.error === "request_unavailable") {
      return Response.json(result, { status: 409 });
    }
    return Response.json(result, { status: result.error === "unknown_inbox" ? 404 : 422 });
  } catch (error) {
    console.error("Could not save failed inbox message", error);
    return Response.json({ error: "store_unavailable" }, { status: 503 });
  }
}

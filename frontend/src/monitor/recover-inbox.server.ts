import { execFile } from "node:child_process";
import { resolve } from "node:path";

import { guardLocalJson } from "./local-guard.server";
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
  const rejected = guardLocalJson(request, url);
  if (rejected) return rejected;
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

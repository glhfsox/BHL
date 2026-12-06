import { DatabaseSync } from "node:sqlite";

import type { StoreReply } from "../src/lib/api";
import { dbFileExists, resolveDbPath } from "./paths.ts";
import { readSnapshot } from "./snapshot.ts";
import { runStoreCli } from "./store-cli.ts";

const LOCAL_HOSTS = ["localhost", "127.0.0.1", "[::1]"];

const unavailable = () => Response.json({ error: "store_unavailable" }, { status: 503 });

/** GET /api/snapshot: read-only view of the store. */
export function handleSnapshot(request: Request, dbPath: string = resolveDbPath()): Response {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response(null, { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  if (!dbFileExists(dbPath)) return unavailable();
  let db: DatabaseSync | null = null;
  try {
    db = new DatabaseSync(dbPath, { readOnly: true });
    db.exec("PRAGMA busy_timeout = 5000");
    return Response.json(readSnapshot(db), { headers: { "Cache-Control": "no-store" } });
  } catch (error) {
    console.error("Could not read the store", error);
    return unavailable();
  } finally {
    try {
      db?.close();
    } catch {
      // already closed
    }
  }
}

const UNPROCESSABLE = new Set([
  "bad_decision", "bad_json", "bad_action", "bad_changes", "bad_items", "bad_quantity",
  "bad_location", "bad_casualties", "unknown_sku", "item_twice",
]);

/** Store error code -> HTTP status. Everything else (already_decided, refusals) is a moved state: 409. */
export function statusFor(reply: StoreReply): number {
  const error = reply.error;
  if (!error) return reply.ok ? 200 : 503;
  if (error === "store_unavailable") return 503;
  if (error === "unknown_proposal" || error === "unknown_request") return 404;
  if (UNPROCESSABLE.has(error)) return 422;
  return 409;
}

/** POST handler shared by /api/decide and /api/edit-request: checks, then `python -m store <subcommand>`. */
export async function handleStorePost(
  subcommand: "decide" | "edit-request",
  request: Request,
  dbPath: string = resolveDbPath(),
): Promise<Response> {
  if (request.method !== "POST") {
    return new Response(null, { status: 405, headers: { Allow: "POST" } });
  }
  const url = new URL(request.url);
  if (!LOCAL_HOSTS.includes(url.hostname) || request.headers.get("origin") !== url.origin) {
    return Response.json({ error: "local_only" }, { status: 403 });
  }
  if (request.headers.get("content-type")?.split(";", 1)[0]?.trim() !== "application/json") {
    return Response.json({ error: "expected_json" }, { status: 415 });
  }
  if (!dbFileExists(dbPath)) return unavailable();
  try {
    const reply = await runStoreCli<StoreReply>(subcommand, await request.text(), dbPath);
    return Response.json(reply, { status: statusFor(reply) });
  } catch (error) {
    console.error(`Could not run store ${subcommand}`, error);
    return unavailable();
  }
}

export const handleDecide = (request: Request, dbPath?: string) =>
  handleStorePost("decide", request, dbPath);
export const handleEditRequest = (request: Request, dbPath?: string) =>
  handleStorePost("edit-request", request, dbPath);

/** Dispatches /api/* paths; null when the path is not ours. */
export async function handleApi(request: Request, dbPath?: string): Promise<Response | null> {
  switch (new URL(request.url).pathname) {
    case "/api/snapshot":
      return handleSnapshot(request, dbPath);
    case "/api/decide":
      return handleDecide(request, dbPath);
    case "/api/edit-request":
      return handleEditRequest(request, dbPath);
    default:
      return null;
  }
}

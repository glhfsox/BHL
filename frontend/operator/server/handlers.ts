import { DatabaseSync } from "node:sqlite";

import type { StoreReply } from "../src/lib/api";
import { dbFileExists, resolveDbPath } from "./paths.ts";
import { agentStatus, runAgentCommand } from "./agent.ts";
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
    return Response.json(readSnapshot(db, Date.now(), agentStatus()), { headers: { "Cache-Control": "no-store" } });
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

/** Checks shared by every POST: method, local host and origin, JSON content type. Null when fine. */
function postGuard(request: Request): Response | null {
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
  return null;
}

/** POST handler shared by /api/decide, /api/edit-request and /api/recover-inbox: checks, then `python -m store <subcommand>`. */
export async function handleStorePost(
  subcommand: "decide" | "edit-request" | "recover-inbox",
  request: Request,
  dbPath: string = resolveDbPath(),
): Promise<Response> {
  const refused = postGuard(request);
  if (refused) return refused;
  if (!dbFileExists(dbPath)) return unavailable();
  try {
    let payload = await request.text();
    if (subcommand === "recover-inbox") payload = toStoreRecover(payload);
    const reply = await runStoreCli<StoreReply>(subcommand, payload, dbPath);
    if (subcommand === "recover-inbox") {
      if (reply.requestId) reply.request_id = reply.requestId;
      return Response.json(reply, { status: recoverStatus(reply) });
    }
    return Response.json(reply, { status: statusFor(reply) });
  } catch (error) {
    console.error(`Could not run store ${subcommand}`, error);
    return unavailable();
  }
}

/** The UI's RecoverInboxBody -> the store's recover-inbox JSON. Anything unreadable is passed on as is: the store answers bad_json / bad_*. */
export function toStoreRecover(text: string): string {
  let b: Record<string, unknown>;
  try {
    const parsed: unknown = JSON.parse(text);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return text;
    b = parsed as Record<string, unknown>;
  } catch {
    return text;
  }
  const place = b["place"] && typeof b["place"] === "object" ? (b["place"] as Record<string, unknown>) : null;
  const repeat = typeof b["target"] === "string" && b["target"] !== "new";
  const out: Record<string, unknown> = {
    inboxId: b["inboxId"],
    mode: repeat ? "repeat" : "new",
    items: b["items"],
  };
  if (repeat) out["requestId"] = b["target"];
  else {
    out["sender"] = b["sender"];
    if (place) {
      out["xKm"] = place["x_km"];
      out["yKm"] = place["y_km"];
    }
    if (b["casualties"] !== undefined) out["casualties"] = b["casualties"];
  }
  return JSON.stringify(out);
}

/** recover-inbox replies {requestId} or {error}: stale inbox row or repeat target is 409, unknown_inbox 404, the rest 422 (as ELEOS). */
export function recoverStatus(reply: StoreReply & { requestId?: string }): number {
  if (reply.requestId) return 200;
  if (reply.error === "inbox_not_failed" || reply.error === "request_unavailable") return 409;
  if (reply.error === "unknown_inbox") return 404;
  if (reply.error === "store_unavailable") return 503;
  return 422;
}

/** POST /api/agent: body is an AgentCommand (see agent.ts). */
export async function handleAgent(request: Request, dbPath: string = resolveDbPath()): Promise<Response> {
  const refused = postGuard(request);
  if (refused) return refused;
  if (!dbFileExists(dbPath)) return unavailable();
  let body: unknown;
  try {
    body = JSON.parse(await request.text());
  } catch {
    return Response.json({ ok: false, error: "bad_command", message: "bad_json" }, { status: 422 });
  }
  try {
    const { status, reply } = await runAgentCommand(body, dbPath);
    return Response.json(reply, { status });
  } catch (error) {
    console.error("Could not run the agent command", error);
    return Response.json({ ok: false, error: "agent_unavailable" }, { status: 503 });
  }
}

export const handleDecide = (request: Request, dbPath?: string) =>
  handleStorePost("decide", request, dbPath);
export const handleEditRequest = (request: Request, dbPath?: string) =>
  handleStorePost("edit-request", request, dbPath);
export const handleRecoverInbox = (request: Request, dbPath?: string) =>
  handleStorePost("recover-inbox", request, dbPath);

/** Dispatches /api/* paths; null when the path is not ours. */
export async function handleApi(request: Request, dbPath?: string): Promise<Response | null> {
  switch (new URL(request.url).pathname) {
    case "/api/snapshot":
      return handleSnapshot(request, dbPath);
    case "/api/decide":
      return handleDecide(request, dbPath);
    case "/api/edit-request":
      return handleEditRequest(request, dbPath);
    case "/api/recover-inbox":
      return handleRecoverInbox(request, dbPath);
    case "/api/agent":
      return handleAgent(request, dbPath);
    default:
      return null;
  }
}

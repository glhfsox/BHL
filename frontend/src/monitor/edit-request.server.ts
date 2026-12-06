import { dbFileExists, resolveDbPath } from "./sqlite-source";
import { runStoreCli } from "./store-cli.server";

interface EditReply {
  ok?: boolean;
  error?: string;
  message?: string;
  [key: string]: unknown;
}

const UNPROCESSABLE = new Set([
  "bad_items",
  "unknown_sku",
  "item_twice",
  "bad_quantity",
  "bad_location",
  "bad_casualties",
  "same_request",
  "bad_reason",
  "bad_action",
  "bad_json",
]);

/** POST /api/edit-request: runs `python -m store edit-request` and maps the store's reply to a status. */
export async function editRequest(request: Request, url: URL): Promise<Response> {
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
    const reply = await runStoreCli<EditReply>("edit-request", await request.text(), dbPath);
    const error = reply.error;
    if (!error) return Response.json(reply, { status: reply.ok ? 200 : 503 });
    if (error === "store_unavailable") return Response.json(reply, { status: 503 });
    if (error === "unknown_request") return Response.json(reply, { status: 404 });
    if (UNPROCESSABLE.has(error)) return Response.json(reply, { status: 422 });
    // request_closed, below_sent, merge_in_flight, cancel_in_flight: the state moved.
    return Response.json(reply, { status: 409 });
  } catch (error) {
    console.error("Could not edit request", error);
    return Response.json({ error: "store_unavailable" }, { status: 503 });
  }
}

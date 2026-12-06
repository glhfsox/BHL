// The console's local API: served by the Vite dev server (server/ plugin), read by the browser.
// Shared by the server team (server/*) and the UI team (src/components/*). Change only together.
// Store replies follow contracts/data/store.md#decide-a-proposal-from-a-ui and #edit-a-request-from-a-ui.

import type { InboxMessage, Request } from "./types";

/** One row of a proposal's seven checks (contracts/ai/events.md). */
export interface ProposalCheck {
  check: string;
  ok: boolean;
  detail: string;
}

/** An open proposal_made event: no later event of its round yet. */
export interface OpenProposal {
  /** events.id of proposal_made: the proposal_id for decide. */
  id: number;
  requestId: string;
  at: string;
  roundId: string;
  attempt: number;
  droneId: string;
  spoolTypeId: string;
  /** sku -> quantity loaded. */
  items: Record<string, number>;
  scoreTotal: number | null;
  distanceKm: number;
  cargoKg: number;
  checks: ProposalCheck[];
  /** Card text as the IDE chat shows it, null when absent. */
  card: string | null;
  /** true when the request was needs_clarification (approve then splits). */
  split: boolean;
}

export interface CatalogItem {
  sku: string;
  name: string;
  unit: string;
}

export interface DroneRow {
  id: string;
  status: string;
}

export interface SpoolTypeRow {
  id: string;
  lengthKm: number;
}

/** GET /api/snapshot */
export interface Snapshot {
  source: "store" | "demo";
  takenAt: string; // ISO UTC
  requests: Request[]; // every request not closed, plus closed today
  proposals: OpenProposal[]; // oldest first
  inbox: InboxMessage[];
  catalog: CatalogItem[];
  drones: DroneRow[];
  spoolTypes: SpoolTypeRow[];
}

export type Decision = "approve" | "skip" | "drone_unavailable" | "hold" | "other";

/** Operator edit of a proposal before approve (#85). items replaces the whole load. */
export interface ProposalChanges {
  drone_id?: string;
  spool_type_id?: string;
  items?: Record<string, number>;
}

/** POST /api/decide body (passed to `python -m store decide` as is). */
export interface DecideBody {
  proposal_id: number;
  decision: Decision;
  reason_text?: string; // required for "other"
  changes?: ProposalChanges; // only with approve
}

/** POST /api/edit-request body (passed to `python -m store edit-request` as is). */
export type EditRequestBody =
  | {
      action: "edit";
      request_id: string;
      changes: {
        items?: { sku: string; quantity: number | null }[];
        place?: { x_km: number; y_km: number; note?: string };
        casualties?: number;
      };
      reason_text?: string;
    }
  | { action: "merge"; request_id: string; into: string }
  | { action: "cancel"; request_id: string; reason_text: string };

/** Reply of both POST endpoints: the store CLI's JSON as is. HTTP status: 200 ok, 404 unknown_*, 409 refused/already_decided, 422 bad_*, 503 store_unavailable. */
export interface StoreReply {
  ok?: boolean;
  error?: string;
  message?: string;
  flight_id?: string;
  new_request_id?: string;
  unchanged?: string;
  request_id?: string;
  state?: string;
}

async function post(path: string, body: unknown): Promise<StoreReply> {
  try {
    const res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    return (await res.json()) as StoreReply;
  } catch (e) {
    return { error: "store_unavailable", message: String(e) };
  }
}

export const decide = (body: DecideBody) => post("/api/decide", body);
export const editRequest = (body: EditRequestBody) => post("/api/edit-request", body);

export async function fetchSnapshot(): Promise<Snapshot> {
  const res = await fetch("/api/snapshot");
  if (!res.ok) throw new Error(`snapshot ${res.status}`);
  return (await res.json()) as Snapshot;
}

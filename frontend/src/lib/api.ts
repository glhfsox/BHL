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
  /** inbox rows with status failed, oldest first: for the Recover form (#55). */
  failedInbox: FailedInboxRow[];
  /** the dispatch agent round started from this console (ai/run-cli.sh next). */
  agent: AgentStatus;
}

export interface FailedInboxRow {
  id: number;
  text: string;
  error: string | null;
  receivedAt: string; // ISO UTC
}

export interface AgentStatus {
  /** a `run-cli.sh next` started by this server is still running (it waits for decisions). */
  roundRunning: boolean;
  /** last lines it printed, newest last (at most 40). */
  lastOutput: string[];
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

/** Reply of the store POST endpoints: the store CLI's JSON as is. HTTP status: 200 ok, 404 unknown_*, 409 refused/already_decided, 422 bad_*, 503 store_unavailable. */
export interface StoreReply {
  ok?: boolean;
  error?: string;
  message?: string;
  flight_id?: string;
  new_request_id?: string;
  unchanged?: string;
  request_id?: string;
  /** recover-inbox: the request that was created or updated. */
  requestId?: string;
  state?: string;
}

/** POST /api/recover-inbox body: the server translates it to the store's recover-inbox JSON (mode, requestId, xKm, yKm; contracts/data/store.md, #55). Reply: {requestId, request_id} or {error, message}. */
export interface RecoverInboxBody {
  inboxId: number;
  /** "new" makes a new request; an existing request id records a repeat into it. */
  target: "new" | string;
  sender?: string;
  items: { sku: string; quantity: number | null }[];
  place?: { x_km: number; y_km: number; note?: string };
  casualties?: number;
}

/** Agent commands, run through ai/run-cli.sh (same as the IDE's /next, /outcome, /release, /drone) or the store (hold). */
export type AgentCommand =
  | { command: "next" }
  | { command: "outcome"; flight_id: string; outcome: "delivered" | "lost" | "returned"; cause?: string }
  | { command: "release"; request_id: string }
  | { command: "hold"; request_id: string; reason_text: string }
  | { command: "drone"; drone_id: string; status: "ready" | "maintenance"; reason?: string };

/** Reply of POST /api/agent: ok + the text the IDE chat would show (next: started, returns at once). */
export interface AgentReply {
  ok: boolean;
  text?: string;
  error?: string; // round_running, refused, bad_command, agent_unavailable
  message?: string;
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

export const recoverInbox = (body: RecoverInboxBody) => post("/api/recover-inbox", body);
export const agent = (body: AgentCommand) => post("/api/agent", body) as Promise<AgentReply & StoreReply>;

export async function fetchSnapshot(): Promise<Snapshot> {
  const res = await fetch("/api/snapshot");
  if (!res.ok) throw new Error(`snapshot ${res.status}`);
  return (await res.json()) as Snapshot;
}

export const AGENT_ERRORS: Record<string, string> = {
  round_running: "A round is already running.",
  agent_unavailable: "The agent is not available (is ai/run-cli.sh installed and Ollama running?).",
};

/** The line shown after an agent command (outcome, hold, release). */
export function replyText(r: { ok?: boolean; text?: string; error?: string; message?: string }): { ok: boolean; text: string } {
  if (r.ok) return { ok: true, text: r.text ?? "Done." };
  const base = r.error ? (AGENT_ERRORS[r.error] ?? r.error) : "failed";
  return { ok: false, text: r.message ? `${base} ${r.message}` : base };
}

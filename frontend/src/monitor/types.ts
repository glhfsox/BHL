export type RequestStatus = "open" | "in_progress" | "needs_clarification" | "closed";
/** Exactly the store's flights.status values (contracts/data/store.md). */
export type FlightStatus = "approved" | "in_flight" | "overdue" | "delivered" | "returned" | "lost";
export type AuditKind =
  "message" | "request" | "clarification" | "decision" | "flight" | "report" | "status" | "edit";

export interface ItemDef {
  key: string;
  /** Plural noun, or the substance when a unit is set ("water"). */
  name: string;
  singular: string;
  unit?: string;
}

export interface RequestedItem extends ItemDef {
  requested: number;
}

/** Kilometres on the store's local grid: the post is at (map.post), x east, y north, may be negative. */
export interface RequestLocation {
  xKm: number;
  yKm: number;
  /** The sender's own words for the place, else "x, y km". */
  label: string;
  /** Who set the position ("operator" for a manual save), null when intake read it. */
  source: "operator" | null;
}

export interface Landmark {
  name: string;
  xKm: number;
  yKm: number;
  note: string | null;
}

export interface MapFrame {
  /** The depot / post (kb_params.post_x_km, post_y_km), the origin of the grid. */
  post: { xKm: number; yKm: number };
  landmarks: Landmark[];
}

/** One row of the store's v_item_needs, keyed like the request's items. */
export interface ItemNeed {
  key: string;
  requested: number;
  delivered: number;
  /** Loaded on approved, in_flight and overdue flights. */
  inFlight: number;
  /** requested - delivered: still needed if everything in the air is lost. */
  confirmedNeed: number;
  /** requested - delivered - in flight: still to be planned. */
  plannedNeed: number;
}

/** An item named without a quantity (request_unclear_items); never counted in needs. */
export interface UnclearItem extends ItemDef {
  quote: string;
  question: string;
}

export interface RequestMessage {
  id: string;
  receivedAt: string;
  channel: string;
  text: string;
}

export interface EvidenceField {
  field: string;
  value: string;
  /** Exact substring of the radio message, or null when the message does not state the field. */
  quote: string | null;
  source?: "operator";
}

export interface ResupplyRequest {
  id: string;
  sender: string;
  status: RequestStatus;
  receivedAt: string;
  /** The first message (or a stand-in made from the sender's quote); `messages[0]` when any. */
  message: RequestMessage;
  /** Every message linked to the request, oldest first: repeats and corrections included. */
  messages: RequestMessage[];
  location: RequestLocation | null;
  items: RequestedItem[];
  /** Per item amounts from v_item_needs (fixture: same rules). Components never recompute them. */
  needs: ItemNeed[];
  /** Items still waiting for a quantity, all of them. */
  unclearItems: UnclearItem[];
  /** On hold (hold_request): a state of its own, separate from `status`. */
  held: boolean;
  heldReason: string | null;
  /** Cancelled by the operator (a merge counts): the request is closed and leaves the queue. */
  cancelled?: boolean;
  cancelReason?: string | null;
  /** Casualties as the store has them; null when unknown. */
  casualties?: number | null;
  evidence: EvidenceField[];
  /** The agent's own one-line explanation of the current state. */
  stateNote: string;
  reopened?: { at: string; reason: string };
  clarification?: { missingField: string; draftQuestion: string; draftedAt: string };
}

export interface Flight {
  id: string;
  requestId: string;
  droneId: string | null;
  /** Destination on the store grid, null when unknown. */
  destination: { xKm: number; yKm: number } | null;
  status: FlightStatus;
  approvedAt: string;
  launchedAt: string;
  reportDueAt: string;
  reportedAt: string | null;
  loaded: Record<string, number>;
  reported: Record<string, number> | null;
  cause: string | null;
  reportText: string | null;
}

export interface AuditEvent {
  id: string;
  requestId: string;
  at: string;
  kind: AuditKind;
  source: string;
  summary: string;
  prevHash: string;
  hash: string;
}

export interface InboxRow {
  id: number;
  text: string;
  receivedAt: string;
  attempts: number;
  error: string | null;
}

/** Intake backlog: rows the agent has not turned into a request yet. */
export interface InboxBacklog {
  pendingCount: number;
  failedCount: number;
  /** Oldest first, at most INBOX_ROW_LIMIT rows each; the counts are totals. */
  pending: InboxRow[];
  failed: InboxRow[];
}

export const INBOX_ROW_LIMIT = 50;

/** One row of a proposal's seven checks, in the contract's order (contracts/ai/events.md). */
export interface ProposalCheck {
  check: string;
  ok: boolean;
  /** Short human text, e.g. "2.38 / 3.0 kg", "D-1 ready", "short: tourniquet 2". */
  detail: string;
}

/** An open proposal_made event: no later event of its round yet (contracts/ai/events.md#from-a-ui-71). */
export interface OpenProposal {
  /** events.id of proposal_made: the proposal_id for `store decide`. */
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
  /** The card text exactly as the IDE chat shows it, null when absent. */
  card: string | null;
}

export interface FleetDrone {
  droneId: string;
  status: string;
}

export interface SpoolStock {
  spoolTypeId: string;
  onHand: number;
}

export interface Snapshot {
  takenAt: string;
  requests: ResupplyRequest[];
  flights: Flight[];
  audit: AuditEvent[];
  map: MapFrame;
  inbox: InboxBacklog;
  /** Every item the store knows (items table); used by the request edit form. */
  catalog?: ItemDef[];
  /** Open agent proposals, oldest first. */
  proposals: OpenProposal[];
  /** Drones and their status, for editing a proposal. */
  fleet: FleetDrone[];
  /** Spools on hand per type, for editing a proposal. */
  spools: SpoolStock[];
  failedInbox?: {
    messages: { id: number; text: string; error: string | null; receivedAt: string }[];
    catalog: ItemDef[];
  };
}

export type Freshness =
  { state: "fresh" } | { state: "stale"; lastAttemptAt: string; reason: string };

export interface SnapshotResult {
  /** The last snapshot that was read successfully. */
  snapshot: Snapshot;
  freshness: Freshness;
}

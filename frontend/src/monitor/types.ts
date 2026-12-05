export type RequestStatus = "open" | "in_progress" | "needs_clarification" | "closed";
export type FlightStatus = "in_flight" | "delivered" | "overdue" | "lost";
export type AuditKind =
  "message" | "request" | "clarification" | "decision" | "flight" | "report" | "status";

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

export interface GridLocation {
  /** Kilometre grid square (south-west corner) on the fictional grid. */
  easting: number;
  northing: number;
  /** Position inside the square, 0–1 from its south-west corner. */
  dx: number;
  dy: number;
  label: string;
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
  message: { id: string; receivedAt: string; channel: string; text: string };
  location: GridLocation | null;
  items: RequestedItem[];
  evidence: EvidenceField[];
  /** The agent's own one-line explanation of the current state. */
  stateNote: string;
  reopened?: { at: string; reason: string };
  clarification?: { missingField: string; draftQuestion: string; draftedAt: string };
}

export interface Flight {
  id: string;
  requestId: string;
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

export interface Snapshot {
  takenAt: string;
  requests: ResupplyRequest[];
  flights: Flight[];
  audit: AuditEvent[];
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

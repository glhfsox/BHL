// Read-only adapter for the local SQLite store (contracts/data/store.md). Server-only:
// import it through a dynamic import() inside a server function so that node:sqlite and
// node:fs never reach the client bundle. It maps store rows onto the dashboard types and
// never writes; the store's own processes (intake, agent, simulator) are the only writers.
import { existsSync } from "node:fs";
import { basename, dirname, isAbsolute, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

import type { SnapshotSource } from "./source";
import type {
  AuditEvent,
  AuditKind,
  FleetDrone,
  Flight,
  FlightStatus,
  InboxBacklog,
  InboxRow,
  ItemDef,
  ItemNeed,
  Landmark,
  MapFrame,
  OpenProposal,
  ProposalCheck,
  RequestLocation,
  RequestMessage,
  RequestStatus,
  ResupplyRequest,
  Snapshot,
  SnapshotResult,
  SpoolStock,
  UnclearItem,
} from "./types";
import { INBOX_ROW_LIMIT } from "./types";

const DEFAULT_DB_PATH = "data/var/bhl.db";
const CHANNEL = "Radio net log";

type Row = Record<string, unknown>;

/** Repo root: the parent of frontend/ when started from it, else the working directory. */
export function repoRoot(): string {
  const cwd = process.cwd();
  return basename(cwd) === "frontend" ? dirname(cwd) : cwd;
}

/** `BHL_DB_PATH`, else `data/var/bhl.db`; a relative path is taken from the repo root. */
export function resolveDbPath(): string {
  const path = process.env.BHL_DB_PATH || DEFAULT_DB_PATH;
  return isAbsolute(path) || path === ":memory:" ? path : resolve(repoRoot(), path);
}

export function dbFileExists(path = resolveDbPath()): boolean {
  return existsSync(path);
}

// --- small helpers -------------------------------------------------------------------

const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** ISO UTC as the store writes it; "YYYY-MM-DD HH:MM:SS" (SQLite's own format) is converted. */
function iso(v: unknown): string {
  const s = str(v);
  if (!s) return "";
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(s)) return `${s.replace(" ", "T")}Z`;
  return s;
}

function addMinutes(at: string, minutes: number): string {
  const ms = Date.parse(at);
  if (Number.isNaN(ms)) return at;
  return new Date(ms + minutes * 60_000).toISOString().replace(/\.\d{3}Z$/, "Z");
}

const all = (db: DatabaseSync, sql: string) => db.prepare(sql).all() as Row[];

/** Optional tables may be missing (inbox, items): degrade to no rows. */
function tryAll(db: DatabaseSync, sql: string): Row[] {
  try {
    return all(db, sql);
  } catch {
    return [];
  }
}

function parseJson(text: unknown): Record<string, unknown> {
  try {
    const v: unknown = JSON.parse(typeof text === "string" ? text : "{}");
    return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

function groupBy(rows: Row[], key: string): Map<string, Row[]> {
  const map = new Map<string, Row[]>();
  for (const row of rows) {
    const k = String(row[key]);
    const group = map.get(k);
    if (group) group.push(row);
    else map.set(k, [row]);
  }
  return map;
}

// --- items ---------------------------------------------------------------------------

/** Catalog row → display names. Countable units get a plural noun; measures keep the unit. */
function itemDef(sku: string, name: string | null, unit: string | null): ItemDef {
  if (!name) return { key: sku, name: sku, singular: sku };
  const singular = name.toLowerCase();
  const u = unit?.toLowerCase();
  if (!u || u === "pcs" || u === "box") {
    // "5.56 ammunition, box of 30" already says its count: no plural.
    const plain = singular.endsWith("s") || /[\d,]/.test(singular);
    return { key: sku, name: plain ? singular : `${singular}s`, singular };
  }
  return { key: sku, name: singular, singular, unit: u === "l" ? "L" : (unit ?? undefined) };
}

// --- requests ------------------------------------------------------------------------

function toLocation(
  x: unknown,
  y: unknown,
  note: unknown,
  source: unknown,
): RequestLocation | null {
  const xKm = num(x);
  const yKm = num(y);
  if (xKm === null || yKm === null) return null;
  return {
    xKm,
    yKm,
    label: str(note) ?? `${xKm.toFixed(1)}, ${yKm.toFixed(1)} km`,
    source: source === "operator" ? "operator" : null,
  };
}

function stateNote(
  status: RequestStatus,
  row: Row,
  flightCount: number,
  question: string | null,
  cancelReason?: string,
  pastFlightCount = 0,
): string {
  const parts: string[] = [];
  const split = str(row.split_from);
  if (split) parts.push(`Split from ${split}.`);
  if (row.held) {
    const reason = str(row.held_reason);
    parts.push(reason ? `On hold: ${reason}.` : "On hold.");
  }
  if (status === "needs_clarification") {
    parts.push(
      question
        ? `Waiting for clarification: ${question}`
        : "Waiting for clarification from the sender.",
    );
  } else if (status === "in_progress") {
    parts.push(
      `${flightCount} flight${flightCount === 1 ? "" : "s"} approved or in the air for the outstanding quantity.`,
    );
  } else if (status === "closed") {
    parts.push(cancelReason === undefined ? "Nothing is outstanding." : cancelReason);
  } else {
    parts.push(
      pastFlightCount > 0
        ? "Earlier flights did not cover the request; the rest is still needed."
        : "No flight has been approved yet.",
    );
  }
  return parts.join(" ");
}

function readRequests(db: DatabaseSync, flights: Flight[]): ResupplyRequest[] {
  const catalog = new Map<string, ItemDef>();
  for (const r of tryAll(db, "SELECT sku, name, unit FROM items")) {
    const sku = String(r.sku);
    catalog.set(sku, itemDef(sku, str(r.name), str(r.unit)));
  }
  const def = (sku: string) => catalog.get(sku) ?? itemDef(sku, null, null);

  const rows = all(
    db,
    `SELECT r.*, s.state, s.held FROM requests r
     JOIN v_request_state s ON s.request_id = r.id ORDER BY r.received_at, r.id`,
  );
  const items = groupBy(
    all(db, "SELECT request_id, sku, requested, quote FROM request_items ORDER BY rowid"),
    "request_id",
  );
  const unclear = groupBy(
    tryAll(db, "SELECT request_id, sku, quote, question FROM request_unclear_items ORDER BY rowid"),
    "request_id",
  );
  const needRows = groupBy(
    tryAll(
      db,
      `SELECT request_id, sku, requested, delivered, in_flight, confirmed_need, planned_need
       FROM v_item_needs`,
    ),
    "request_id",
  );
  const messages = groupBy(
    tryAll(
      db,
      `SELECT rm.request_id, i.id, i.text, i.received_at
       FROM request_messages rm JOIN inbox i ON i.id = rm.inbox_id ORDER BY i.id`,
    ),
    "request_id",
  );
  // Operator cancels (store #84); old stores lack the columns, then nothing is cancelled.
  const cancelState = new Map<string, { reason: string | null }>();
  for (const c of tryAll(
    db,
    "SELECT id, cancelled_reason FROM requests WHERE cancelled_at IS NOT NULL",
  )) {
    cancelState.set(String(c.id), { reason: str(c.cancelled_reason) });
  }
  const flightCount = new Map<string, number>();
  const pastFlightCount = new Map<string, number>();
  for (const f of flights) {
    const live = f.status === "approved" || f.status === "in_flight" || f.status === "overdue";
    const counts = live ? flightCount : pastFlightCount;
    counts.set(f.requestId, (counts.get(f.requestId) ?? 0) + 1);
  }

  return rows.map((r): ResupplyRequest => {
    const id = String(r.id);
    const status = String(r.state) as RequestStatus;
    const receivedAt = iso(r.received_at);
    const rawItems = items.get(id) ?? [];
    const location = toLocation(r.x_km, r.y_km, r.location_note, r["location_source"]);
    const rawUnclear = unclear.get(id) ?? [];
    const firstUnclear = rawUnclear[0];
    const unclearItems: UnclearItem[] = rawUnclear.map((u) => ({
      ...def(String(u.sku)),
      quote: String(u.quote ?? ""),
      question: String(u.question ?? ""),
    }));
    const needs: ItemNeed[] = (needRows.get(id) ?? []).map((n) => ({
      key: String(n.sku),
      requested: Number(n.requested),
      delivered: Number(n.delivered),
      inFlight: Number(n.in_flight),
      confirmedNeed: Number(n.confirmed_need),
      plannedNeed: Number(n.planned_need),
    }));
    const clarificationText = str(r.clarification);

    const evidence: ResupplyRequest["evidence"] = [
      { field: "Sender", value: str(r.sender) ?? "Unknown", quote: str(r.sender_quote) },
      {
        field: "Location",
        value: location?.label ?? "Not stated",
        quote: str(r.location_note),
        ...(r["location_source"] === "operator" ? { source: "operator" as const } : {}),
      },
    ];
    if (Number(r.casualties) > 0 || str(r.casualties_quote)) {
      evidence.push({
        field: "Casualties",
        value: String(r.casualties),
        quote: str(r.casualties_quote),
      });
    }
    for (const i of rawItems) {
      evidence.push({
        field: capitalize(def(String(i.sku)).name),
        value: String(i.requested),
        quote: i["quote"] === "entered by operator" ? null : str(i["quote"]),
        ...(i["quote"] === "entered by operator" ? { source: "operator" as const } : {}),
      });
    }

    const requestMessages: RequestMessage[] = (messages.get(id) ?? []).map((m) => ({
      id: `M-${m.id}`,
      receivedAt: iso(m.received_at),
      channel: CHANNEL,
      text: String(m.text ?? ""),
    }));
    const message = requestMessages[0] ?? {
      id: "",
      receivedAt,
      channel: CHANNEL,
      text: str(r.sender_quote) ?? "",
    };

    const request: ResupplyRequest = {
      id,
      sender: str(r.sender) ?? "Unknown",
      status,
      receivedAt,
      message,
      messages: requestMessages,
      location,
      items: rawItems.map((i) => ({ ...def(String(i.sku)), requested: Number(i.requested) })),
      needs,
      unclearItems,
      held: Boolean(r.held),
      heldReason: r.held ? str(r.held_reason) : null,
      ...(cancelState.get(id)
        ? { cancelled: true, cancelReason: cancelState.get(id)?.reason ?? null }
        : {}),
      ...(r.casualties === null || r.casualties === undefined
        ? {}
        : { casualties: Number(r.casualties) }),
      evidence,
      stateNote: stateNote(
        status,
        r,
        flightCount.get(id) ?? 0,
        str(firstUnclear?.question) ?? clarificationText,
        cancelState.has(id)
          ? `Cancelled by the operator${cancelState.get(id)?.reason ? `: ${cancelState.get(id)?.reason}` : ""}.`
          : undefined,
        pastFlightCount.get(id) ?? 0,
      ),
    };
    if (status === "needs_clarification" || clarificationText) {
      request.clarification = {
        missingField: firstUnclear
          ? def(String(firstUnclear.sku)).name
          : location
            ? "details"
            : "location",
        draftQuestion: str(firstUnclear?.question) ?? clarificationText ?? "",
        draftedAt: iso(r.updated_at),
      };
    }
    return request;
  });
}

// --- flights -------------------------------------------------------------------------

// One to one with flights.status: approved (not launched) and returned (came back with its
// cargo, nothing dropped) stay distinct from in_flight and delivered.
const FLIGHT_STATUS: Record<string, FlightStatus> = {
  approved: "approved",
  in_flight: "in_flight",
  overdue: "overdue",
  delivered: "delivered",
  returned: "returned",
  lost: "lost",
};

function readFlights(db: DatabaseSync): Flight[] {
  return all(db, "SELECT * FROM v_flights_live ORDER BY approved_at, flight_id").map((f) => {
    const id = String(f.flight_id);
    const raw = String(f.status);
    const approvedAt = iso(f.approved_at);
    const launchedAt = iso(f.departed_at) || approvedAt;
    const expected = num(f.expected_min);
    const ended = raw === "delivered" || raw === "lost" || raw === "returned";
    const cargo = parseJson(f.cargo) as Record<
      string,
      { loaded?: number; dropped?: number | null }
    >;

    const loaded: Record<string, number> = {};
    const reported: Record<string, number> = {};
    for (const [sku, c] of Object.entries(cargo)) {
      loaded[sku] = Number(c.loaded ?? 0);
      reported[sku] = Number(c.dropped ?? 0);
    }
    const outcome = str(f.outcome);
    const cause = str(f.cause);
    return {
      id,
      requestId: String(f.request_id),
      droneId: str(f.drone_id),
      destination:
        num(f.dest_x_km) !== null && num(f.dest_y_km) !== null
          ? { xKm: Number(f.dest_x_km), yKm: Number(f.dest_y_km) }
          : null,
      status: FLIGHT_STATUS[raw] ?? "in_flight",
      approvedAt,
      launchedAt,
      reportDueAt: expected === null ? launchedAt : addMinutes(launchedAt, expected),
      reportedAt: ended ? iso(f.ended_at) || null : null,
      loaded,
      reported: ended && raw !== "returned" ? reported : null,
      cause,
      reportText: ended ? `${id} report: ${outcome ?? raw}${cause ? ` (${cause})` : ""}.` : null,
    };
  });
}

// --- audit ---------------------------------------------------------------------------

function auditKind(type: string): AuditKind {
  if (type === "request_released" || type === "request_held") return "decision";
  if (type === "request_cancelled") return "edit";
  if (type.includes("clarif")) return "clarification";
  if (type.startsWith("request_") || type === "store_seeded") return "request";
  if (type.startsWith("inbox") || type.startsWith("message")) return "message";
  if (type.startsWith("proposal_") || type.startsWith("round_")) return "decision";
  if (type === "flight_report") return "report";
  if (type.startsWith("flight_")) return "flight";
  return "status"; // drone_*, status changes and anything unknown
}

function auditSource(type: string, payload: Record<string, unknown>): string {
  if (type === "flight_report") {
    return payload.source === "operator" ? "Operator report" : "Flight simulator";
  }
  if (type.startsWith("flight_")) return "Flight simulator";
  if (type.startsWith("request_released") || type.startsWith("request_held")) return "Operator";
  if (type === "request_cancelled") return "Operator";
  if (type.startsWith("request_"))
    return payload["source"] === "operator" ? "Operator" : "Agent · intake";
  if (type.startsWith("proposal_") || type.startsWith("round_")) return "Agent · dispatch";
  if (type.startsWith("drone_")) return "Operator";
  return "Store";
}

/** "qty name" pairs for a payload's items, named from the catalog. */
type Namer = (sku: string, qty: unknown) => string;

function list(v: unknown, name: Namer): string {
  if (Array.isArray(v)) {
    return v
      .map((d) =>
        d && typeof d === "object"
          ? `${(d as Row).qty} ${name(String((d as Row).sku), (d as Row).qty)}`
          : String(d),
      )
      .join(", ");
  }
  if (v && typeof v === "object") {
    return Object.entries(v)
      .map(([k, q]) => `${q} ${name(k, q)}`)
      .join(", ");
  }
  return "";
}

function auditSummary(
  type: string,
  rid: string | null,
  fid: string | null,
  p: Record<string, unknown>,
  name: Namer,
): string {
  const r = rid ?? "request";
  const f = fid ?? "flight";
  const drone = typeof p.drone_id === "string" ? `Drone ${p.drone_id}` : "A drone";
  switch (type) {
    case "request_created":
      return `Request ${r} created.`;
    case "request_updated":
      if (p.source === "operator") {
        const changed = Array.isArray(p.changed) ? p.changed.map(String).join(", ") : "";
        const merged = Array.isArray(p.merged_from)
          ? ` Merged from ${p.merged_from.join(", ")}.`
          : "";
        const why =
          typeof p.reason_text === "string" && p.reason_text ? ` Reason: ${p.reason_text}.` : "";
        return `Operator edited ${r}${changed ? ` (${changed})` : " (confirmed as is)"}.${merged}${why}`;
      }
      return `Request ${r} updated from a new message.`;
    case "request_cancelled": {
      const into =
        typeof p.merged_into === "string" && p.merged_into ? ` Merged into ${p.merged_into}.` : "";
      const why =
        typeof p.reason_text === "string" && p.reason_text ? ` Reason: ${p.reason_text}.` : "";
      return `Request ${r} cancelled by the operator.${into}${why}`;
    }
    case "request_split":
      return `Request ${r} split: unclear items moved to ${p.new_request_id ?? "a new request"}.`;
    case "request_held":
      return `Request ${r} put on hold${p.reason ? `: ${p.reason}` : ""}.`;
    case "request_released":
      return `Request ${r} released from hold.`;
    case "proposal_approved": {
      const items = list(p.items, name);
      const edited = p.edited === true ? " (edited by the operator)" : "";
      return `Operator approved flight ${f} for ${r}${items ? ` with ${items}` : ""}${edited}.`;
    }
    case "proposal_made":
      return `Proposal made for ${r}.`;
    case "proposal_rejected":
      return `Proposal for ${r} rejected${p.reason_tag ? ` (${p.reason_tag})` : ""}.`;
    case "proposal_refused":
      return `Store refused the flight for ${r}${p.refusal ? ` (${p.refusal})` : ""}.`;
    case "round_started":
      return "Dispatch round started.";
    case "round_ended":
      return `Dispatch round ended${p.state ? `: ${p.state}` : ""}.`;
    case "flight_in_flight":
      return `${f} launched${p.expected_min ? `. Expected ${p.expected_min} min` : ""}.`;
    case "flight_overdue":
      return `${f} is overdue: no report after the expected time.`;
    case "flight_report": {
      const dropped = list(p.dropped, name);
      const outcome = capitalize(String(p.outcome ?? "reported"));
      return `${f} report: ${outcome}${p.cause ? ` (${p.cause})` : ""}${dropped ? `. ${dropped} dropped` : ""}.`;
    }
    case "drone_ready":
      return `${drone} is ready.`;
    case "drone_unavailable":
      return `${drone} unavailable${p.reason ? `: ${p.reason}` : ""}.`;
    case "store_seeded":
      return "Store seeded with demo data.";
    default:
      return capitalize(type.replace(/_/g, " ")) + ".";
  }
}

function readAudit(db: DatabaseSync): AuditEvent[] {
  const catalog = new Map<string, ItemDef>();
  for (const r of tryAll(db, "SELECT sku, name, unit FROM items")) {
    catalog.set(String(r.sku), itemDef(String(r.sku), str(r.name), str(r.unit)));
  }
  const name: Namer = (sku, qty) => {
    const def = catalog.get(sku);
    if (!def) return sku;
    return Number(qty) === 1 ? def.singular : def.name;
  };
  return all(db, "SELECT * FROM events ORDER BY id").map((e) => {
    const type = String(e.type);
    const payload = parseJson(e.payload);
    return {
      id: String(e.id),
      requestId: str(e.request_id) ?? "",
      at: iso(e.at),
      kind: auditKind(type),
      source: auditSource(type, payload),
      summary: auditSummary(type, str(e.request_id), str(e.flight_id), payload, name),
      prevHash: String(e.prev_hash),
      hash: String(e.hash),
    };
  });
}

// --- open proposals ------------------------------------------------------------------

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {};

/** "sku n, sku n" from a {sku: n} map. */
const pairs = (v: unknown): string =>
  Object.entries(obj(v))
    .map(([k, n]) => `${k} ${String(n)}`)
    .join(", ");

function checkDetail(c: Obj): string {
  switch (c.check) {
    case "weight":
    case "battery":
    case "fiber":
      return `${String(c.used ?? "?")} / ${String(c.limit ?? "?")} ${String(c.unit ?? "")}`.trim();
    case "stock": {
      const short = pairs(c.short);
      return short ? `short: ${short}` : "ok";
    }
    case "need": {
      const over = pairs(c.over);
      return over ? `over: ${over}` : "ok";
    }
    case "drone":
      return String(c.status ?? "unknown");
    case "request":
      return `${String(c.state ?? "unknown")}${c.held ? " · held" : ""}`;
    default:
      return c.ok ? "ok" : "failed";
  }
}

/** proposal_made events with no later event in their round (contracts/ai/events.md#from-a-ui-71). */
export function readOpenProposals(db: DatabaseSync): OpenProposal[] {
  const rows = tryAll(
    db,
    `SELECT e.id, e.request_id, e.at, e.payload FROM events e
     WHERE e.type = 'proposal_made' AND NOT EXISTS (
       SELECT 1 FROM events n WHERE n.id > e.id
          AND json_extract(n.payload, '$.round_id') = json_extract(e.payload, '$.round_id'))
     ORDER BY e.id`,
  );
  return rows.map((e): OpenProposal => {
    const p = parseJson(e.payload);
    const proposal = obj(p.proposal);
    const score = obj(p.score);
    const checks: ProposalCheck[] = (Array.isArray(p.checks) ? p.checks : []).map((raw) => {
      const c = obj(raw);
      return { check: String(c.check ?? ""), ok: c.ok === true, detail: checkDetail(c) };
    });
    const items: Record<string, number> = {};
    for (const [sku, q] of Object.entries(obj(proposal.items))) items[sku] = Number(q);
    return {
      id: Number(e.id),
      requestId: str(e.request_id) ?? str(proposal.request_id) ?? "",
      at: iso(e.at),
      roundId: String(p.round_id ?? ""),
      attempt: Number(p.attempt ?? 1),
      droneId: String(proposal.drone_id ?? ""),
      spoolTypeId: String(proposal.spool_type_id ?? ""),
      items,
      scoreTotal: num(score.total),
      distanceKm: Number(p.distance_km ?? 0),
      cargoKg: Number(p.cargo_kg ?? 0),
      checks,
      card: str(p.card),
    };
  });
}

// --- public API ----------------------------------------------------------------------

function readMap(db: DatabaseSync): MapFrame {
  const params = new Map(
    tryAll(db, "SELECT key, value_num FROM kb_params WHERE key IN ('post_x_km', 'post_y_km')").map(
      (r) => [String(r.key), num(r.value_num)] as const,
    ),
  );
  const landmarks: Landmark[] = tryAll(
    db,
    "SELECT name, x_km, y_km, note FROM landmarks ORDER BY name",
  ).map((r) => ({
    name: String(r.name),
    xKm: Number(r.x_km),
    yKm: Number(r.y_km),
    note: str(r.note),
  }));
  return {
    post: { xKm: params.get("post_x_km") ?? 0, yKm: params.get("post_y_km") ?? 0 },
    landmarks,
  };
}

function readInbox(db: DatabaseSync): InboxBacklog {
  const side = (status: "pending" | "failed") => {
    const count = tryAll(db, `SELECT COUNT(*) AS n FROM inbox WHERE status = '${status}'`)[0];
    const rows: InboxRow[] = tryAll(
      db,
      `SELECT id, text, received_at, attempts, error FROM inbox
       WHERE status = '${status}' ORDER BY id LIMIT ${INBOX_ROW_LIMIT}`,
    ).map((row) => ({
      id: Number(row.id),
      text: String(row.text ?? ""),
      receivedAt: iso(row.received_at),
      attempts: Number(row.attempts ?? 0),
      error: str(row.error),
    }));
    return { count: Number(count?.n ?? 0), rows };
  };
  const pending = side("pending");
  const failed = side("failed");
  return {
    pendingCount: pending.count,
    failedCount: failed.count,
    pending: pending.rows,
    failed: failed.rows,
  };
}

function readFleet(db: DatabaseSync): FleetDrone[] {
  return tryAll(db, "SELECT drone_id, status FROM fleet ORDER BY drone_id").map((r) => ({
    droneId: String(r["drone_id"]),
    status: String(r["status"]),
  }));
}

function readSpools(db: DatabaseSync): SpoolStock[] {
  return tryAll(db, "SELECT spool_type_id, on_hand FROM v_spools ORDER BY spool_type_id").map(
    (r) => ({ spoolTypeId: String(r["spool_type_id"]), onHand: Number(r["on_hand"]) }),
  );
}

/** Pure mapping of an open store connection onto a snapshot (used by tests too). */
export function readSnapshot(db: DatabaseSync): Snapshot {
  const flights = readFlights(db);
  const failedMessages = tryAll(
    db,
    "SELECT id, text, error, received_at FROM inbox WHERE status = 'failed' ORDER BY id",
  );
  return {
    takenAt: new Date().toISOString(),
    requests: readRequests(db, flights),
    flights,
    audit: readAudit(db),
    map: readMap(db),
    inbox: readInbox(db),
    catalog: tryAll(db, "SELECT sku, name, unit FROM items ORDER BY name, sku").map((row) =>
      itemDef(String(row["sku"]), str(row["name"]), str(row["unit"])),
    ),
    proposals: readOpenProposals(db),
    fleet: readFleet(db),
    spools: readSpools(db),
    ...(failedMessages.length
      ? {
          failedInbox: {
            messages: failedMessages.map((row) => ({
              id: Number(row["id"]),
              text: String(row["text"]),
              error: str(row["error"]),
              receivedAt: iso(row["received_at"]),
            })),
            catalog: tryAll(db, "SELECT sku, name, unit FROM items ORDER BY name, sku").map((row) =>
              itemDef(String(row["sku"]), str(row["name"]), str(row["unit"])),
            ),
          },
        }
      : {}),
  };
}

/**
 * Opens the file per load (other processes write it in WAL mode) and keeps the last good
 * snapshot, so a missing file, a lock or a bad query shows stale data instead of an error.
 */
export function createSqliteSource(path: string = resolveDbPath()): SnapshotSource {
  let last: Snapshot | null = null;
  return {
    async load(): Promise<SnapshotResult> {
      let db: DatabaseSync | null = null;
      try {
        db = new DatabaseSync(path, { readOnly: true });
        db.exec("PRAGMA busy_timeout = 5000");
        last = readSnapshot(db);
        return { snapshot: last, freshness: { state: "fresh" } };
      } catch (err) {
        const now = new Date().toISOString();
        return {
          snapshot: last ?? {
            takenAt: now,
            requests: [],
            flights: [],
            audit: [],
            map: { post: { xKm: 0, yKm: 0 }, landmarks: [] },
            inbox: { pendingCount: 0, failedCount: 0, pending: [], failed: [] },
            proposals: [],
            fleet: [],
            spools: [],
          },
          freshness: {
            state: "stale",
            lastAttemptAt: now,
            reason: err instanceof Error ? err.message.split("\n")[0] : "store not readable",
          },
        };
      } finally {
        try {
          db?.close();
        } catch {
          // already closed or never opened
        }
      }
    },
  };
}

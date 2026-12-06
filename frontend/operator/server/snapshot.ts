// Read-only mapping of the SQLite store (contracts/data/store.md#reading) onto the console's types.
// Ported from frontend/src/monitor/sqlite-source.ts (ELEOS). Never writes.
import type { DatabaseSync } from "node:sqlite";

import type { AgentStatus, CatalogItem, DroneRow, FailedInboxRow, OpenProposal, ProposalCheck, Snapshot, SpoolTypeRow } from "../src/lib/api";
import type {
  Extracted, FlightCard, HistoryEntry, InboxMessage, Need, RadioMessage, Request, RequestState, Urgency,
} from "../src/lib/types";

type Row = Record<string, unknown>;
type Obj = Record<string, unknown>;

const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const obj = (v: unknown): Obj => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {});
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

const all = (db: DatabaseSync, sql: string) => db.prepare(sql).all() as Row[];

/** Optional tables may be missing (old file, no inbox): degrade to no rows. */
function tryAll(db: DatabaseSync, sql: string): Row[] {
  try {
    return all(db, sql);
  } catch {
    return [];
  }
}

function parseJson(text: unknown): Obj {
  try {
    return obj(JSON.parse(typeof text === "string" ? text : "{}"));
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

/** ISO UTC as the store writes it; SQLite's "YYYY-MM-DD HH:MM:SS" is converted. */
function iso(v: unknown): string {
  const s = str(v);
  if (!s) return "";
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(s)) return `${s.replace(" ", "T")}Z`;
  return s;
}

const hms = (v: unknown): string => iso(v).slice(11, 19);
const hm = (v: unknown): string => iso(v).slice(11, 16);

function addMinutes(at: string, minutes: number): string {
  const ms = Date.parse(at);
  return Number.isNaN(ms) ? at : new Date(ms + minutes * 60_000).toISOString();
}

// --- items ---------------------------------------------------------------------------

interface ItemDef {
  sku: string;
  name: string; // lower case, plural for countable
  singular: string;
  unit?: "L";
  urgency: Urgency;
}

const URGENCY = new Set<string>(["life_saving", "ammunition", "water_food", "other"]);
const URGENCY_RANK: Record<Urgency, number> = { life_saving: 0, ammunition: 1, water_food: 2, other: 3 };

function itemDef(sku: string, name: string | null, unit: string | null, level: string | null): ItemDef {
  const urgency = (level && URGENCY.has(level) ? level : "other") as Urgency;
  if (!name) return { sku, name: sku, singular: sku, urgency };
  const singular = name.toLowerCase();
  const u = unit?.toLowerCase();
  if (!u || u === "pcs" || u === "box") {
    const plain = singular.endsWith("s") || /[\d,]/.test(singular);
    return { sku, name: plain ? singular : `${singular}s`, singular, urgency };
  }
  return { sku, name: singular, singular, ...(u === "l" ? { unit: "L" as const } : {}), urgency };
}

function readItems(db: DatabaseSync): Map<string, ItemDef> {
  const map = new Map<string, ItemDef>();
  for (const r of tryAll(db, "SELECT sku, name, unit, urgency_level FROM items")) {
    const sku = String(r["sku"]);
    map.set(sku, itemDef(sku, str(r["name"]), str(r["unit"]), str(r["urgency_level"])));
  }
  return map;
}

// --- open proposals ------------------------------------------------------------------

const pairs = (v: unknown): string =>
  Object.entries(obj(v)).map(([k, n]) => `${k} ${String(n)}`).join(", ");

function checkDetail(c: Obj): string {
  switch (c["check"]) {
    case "weight":
    case "battery":
    case "fiber":
      return `${String(c["used"] ?? "?")} / ${String(c["limit"] ?? "?")} ${String(c["unit"] ?? "")}`.trim();
    case "stock": {
      const short = pairs(c["short"]);
      return short ? `short: ${short}` : "ok";
    }
    case "need": {
      const over = pairs(c["over"]);
      return over ? `over: ${over}` : "ok";
    }
    case "drone":
      return String(c["status"] ?? "unknown");
    case "request":
      return `${String(c["state"] ?? "unknown")}${c["held"] ? " · held" : ""}`;
    default:
      return c["ok"] ? "ok" : "failed";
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
  const clarifying = new Set(
    tryAll(db, "SELECT id FROM requests WHERE status = 'needs_clarification'").map((r) => String(r["id"])),
  );
  return rows.map((e): OpenProposal => {
    const p = parseJson(e["payload"]);
    const proposal = obj(p["proposal"]);
    const score = obj(p["score"]);
    const checks: ProposalCheck[] = (Array.isArray(p["checks"]) ? p["checks"] : []).map((raw) => {
      const c = obj(raw);
      return { check: String(c["check"] ?? ""), ok: c["ok"] === true, detail: checkDetail(c) };
    });
    const items: Record<string, number> = {};
    for (const [sku, q] of Object.entries(obj(proposal["items"]))) items[sku] = Number(q);
    const requestId = str(e["request_id"]) ?? str(proposal["request_id"]) ?? "";
    const card = str(p["card"]);
    return {
      id: Number(e["id"]),
      requestId,
      at: iso(e["at"]),
      roundId: String(p["round_id"] ?? ""),
      attempt: Number(p["attempt"] ?? 1),
      droneId: String(proposal["drone_id"] ?? ""),
      spoolTypeId: String(proposal["spool_type_id"] ?? ""),
      items,
      scoreTotal: num(score["total"]),
      distanceKm: Number(p["distance_km"] ?? 0),
      cargoKg: Number(p["cargo_kg"] ?? 0),
      checks,
      card,
      split: clarifying.has(requestId) || (card !== null && /clear part/i.test(card)),
    };
  });
}

// --- events -> history ---------------------------------------------------------------

type Namer = (sku: string, qty: unknown) => string;

function listOf(v: unknown, name: Namer): string {
  if (Array.isArray(v)) {
    return v
      .map((d) => (d && typeof d === "object" ? `${(d as Row)["qty"]} ${name(String((d as Row)["sku"]), (d as Row)["qty"])}` : String(d)))
      .join(", ");
  }
  return Object.entries(obj(v)).map(([k, q]) => `${q} ${name(k, q)}`).join(", ");
}

function historyEntry(e: Row, name: Namer): HistoryEntry | null {
  const type = String(e["type"]);
  const p = parseJson(e["payload"]);
  const fid = str(e["flight_id"]) ?? "flight";
  const via = p["via"] === "ui" || p["via"] === "ide" ? "operator" : null;
  const time = hm(e["at"]);
  const entry = (source: HistoryEntry["source"], what: string): HistoryEntry => ({ time, source, what });
  switch (type) {
    case "request_created":
      return entry(p["source"] === "operator" || via ? "operator" : "intake", "request created");
    case "request_updated":
      return entry(p["source"] === "operator" || via ? "operator" : "intake", "request updated");
    case "request_split":
      return entry("agent", `split: unclear items moved to ${String(p["new_request_id"] ?? "a new request")}`);
    case "request_held": {
      const reason = str(p["reason"]) ?? "";
      return entry(reason.startsWith("agent") ? "agent" : "operator", reason ? `held: ${reason}` : "held");
    }
    case "request_released":
      return entry("operator", "released from hold");
    case "request_cancelled":
      return entry("operator", `cancelled${str(p["reason_text"]) ? `: ${String(p["reason_text"])}` : ""}`);
    case "proposal_approved": {
      const items = listOf(p["items"], name);
      return entry("operator", `approved ${fid}${items ? ` with ${items}` : ""}${p["via"] ? ` (via ${String(p["via"]).toUpperCase()})` : ""}`);
    }
    case "proposal_rejected":
      return entry("operator", `proposal rejected${str(p["reason_tag"]) ? ` (${String(p["reason_tag"])})` : ""}`);
    case "proposal_made":
      return entry("agent", "proposal made");
    case "proposal_refused":
      return entry("agent", `store refused the flight${str(p["refusal"]) ? ` (${String(p["refusal"])})` : ""}`);
    case "flight_in_flight":
      return entry("simulator", `${fid} took off`);
    case "flight_overdue":
      return entry("simulator", `${fid} overdue`);
    case "flight_report": {
      const outcome = String(p["outcome"] ?? "reported");
      return entry(p["source"] === "operator" ? "operator" : "simulator", `${fid} ${outcome}${str(p["cause"]) ? ` · ${String(p["cause"]).replace(/_/g, " ")}` : ""}`);
    }
    default:
      return null; // round_*, drone_*, store_seeded...: not part of a request's story
  }
}

// --- flights -------------------------------------------------------------------------

const FLIGHT_STATUS: Record<string, FlightCard["status"]> = {
  approved: "In flight",
  in_flight: "In flight",
  overdue: "Overdue",
  delivered: "Delivered",
  lost: "Lost",
  returned: "Returned",
};

const kmText = (n: number) => `${Number.isInteger(n) ? n : n.toFixed(1)} km`;

function cargoText(cargo: Obj, key: "loaded" | "dropped", defs: Map<string, ItemDef>): string {
  return Object.entries(cargo)
    .map(([sku, c]) => ({ sku, qty: Number(obj(c)[key] ?? 0) }))
    .filter((c) => c.qty > 0)
    .map(({ sku, qty }) => {
      const d = defs.get(sku) ?? itemDef(sku, null, null, null);
      const noun = qty === 1 ? d.singular : d.name;
      return d.unit ? `${qty} ${d.unit} ${noun}` : `${qty} ${noun}`;
    })
    .join(", ");
}

function toFlightCard(f: Row, defs: Map<string, ItemDef>, spools: Map<string, number>, events: Row[], name: Namer): FlightCard {
  const raw = String(f["status"]);
  const status = FLIGHT_STATUS[raw] ?? "In flight";
  const ended = raw === "delivered" || raw === "lost" || raw === "returned";
  const cargo = parseJson(f["cargo"]);
  const loaded = cargoText(cargo, "loaded", defs) || "no cargo";
  const dropped = cargoText(cargo, "dropped", defs);
  const approvedAt = iso(f["approved_at"]);
  const start = iso(f["departed_at"]) || approvedAt;
  const expected = num(f["expected_min"]);
  const cause = str(f["cause"]);
  const source = f["report_source"] === "operator" ? "operator" : f["report_source"] === "simulator" ? "simulator" : undefined;
  const spoolKm = spools.get(String(f["spool_type_id"]));
  const what =
    raw === "delivered" ? dropped || loaded
      : raw === "lost" ? `lost${cause ? ` · ${cause.replace(/_/g, " ")}` : ""}`
      : raw === "returned" ? `returned with ${loaded}`
      : `carrying ${loaded}`;
  return {
    id: String(f["flight_id"]),
    status,
    what,
    drone: String(f["drone_id"]),
    spool: spoolKm === undefined ? String(f["spool_type_id"]) : kmText(spoolKm),
    cargo: `${loaded} · ${Number(f["cargo_kg"] ?? 0).toFixed(1)} kg`,
    approved: hm(approvedAt),
    due: expected === null ? "" : hm(addMinutes(start, expected)),
    ...(ended && str(f["ended_at"]) ? { ended: hm(f["ended_at"]) } : {}),
    ...(raw === "lost" && cause ? { cause: cause.replace(/_/g, " ") } : {}),
    ...(source ? { reportedBy: source } : {}),
    history: events.map((e) => historyEntry(e, name)).filter((h): h is HistoryEntry => h !== null),
  };
}

// --- requests ------------------------------------------------------------------------

function statusLine(state: RequestState, held: string | null, flights: FlightCard[], question: string | null): string {
  if (held) return `Held · ${held}`;
  if (state === "needs_clarification") return question ? `Asked: ${question}` : "Waiting for the sender";
  const active = flights.filter((f) => f.status === "In flight" || f.status === "Overdue");
  const overdue = active.find((f) => f.status === "Overdue");
  if (overdue) return `${overdue.id} overdue`;
  if (active.length) return `${active.map((f) => f.id).join(", ")} in flight`;
  if (state === "closed") return "Closed";
  const lost = flights.filter((f) => f.status === "Lost");
  if (lost.length) return `${lost[lost.length - 1]!.id} lost · retry possible`;
  return "Waiting for a flight";
}

function readRequests(db: DatabaseSync, now: number, proposals: OpenProposal[], defs: Map<string, ItemDef>, spools: Map<string, number>): Request[] {
  const name: Namer = (sku, qty) => {
    const d = defs.get(sku);
    return !d ? sku : Number(qty) === 1 ? d.singular : d.name;
  };
  const today = new Date(now).toISOString().slice(0, 10);
  const rows = tryAll(
    db,
    `SELECT r.*, s.state, s.held AS is_held, s.*
     FROM requests r JOIN v_request_state s ON s.request_id = r.id ORDER BY r.received_at, r.id`,
  ).filter((r) => r["state"] !== "closed" || iso(r["updated_at"]).startsWith(today));

  const needRows = groupBy(
    tryAll(db, "SELECT request_id, sku, requested, delivered, in_flight, confirmed_need, planned_need FROM v_item_needs"),
    "request_id",
  );
  const items = groupBy(tryAll(db, "SELECT request_id, sku, requested, quote FROM request_items ORDER BY rowid"), "request_id");
  const unclear = groupBy(tryAll(db, "SELECT request_id, sku, quote, question FROM request_unclear_items ORDER BY rowid"), "request_id");
  const messages = groupBy(
    tryAll(
      db,
      `SELECT rm.request_id, i.id, i.text, i.received_at FROM request_messages rm
       JOIN inbox i ON i.id = rm.inbox_id ORDER BY i.id`,
    ),
    "request_id",
  );
  const events = tryAll(db, "SELECT id, type, request_id, flight_id, at, payload FROM events ORDER BY id");
  const eventsByRequest = groupBy(events.filter((e) => str(e["request_id"])), "request_id");
  const eventsByFlight = groupBy(events.filter((e) => str(e["flight_id"])), "flight_id");
  const flightRows = groupBy(tryAll(db, "SELECT * FROM v_flights_live ORDER BY approved_at, flight_id"), "request_id");
  const proposalFor = new Map(proposals.map((p) => [p.requestId, p]));

  return rows.map((r): Request => {
    const id = String(r["id"]);
    const state = String(r["state"]) as RequestState;
    const heldReason = r["is_held"] || r["held"] ? (str(r["held_reason"]) ?? "on hold") : null;
    const flights = (flightRows.get(id) ?? []).map((f) =>
      toFlightCard(f, defs, spools, eventsByFlight.get(String(f["flight_id"])) ?? [], name),
    );
    const needs: Need[] = (needRows.get(id) ?? []).map((n) => {
      const d = defs.get(String(n["sku"])) ?? itemDef(String(n["sku"]), null, null, null);
      return {
        sku: String(n["sku"]),
        item: capitalize(d.name),
        ...(d.unit ? { unit: d.unit } : {}),
        requested: Number(n["requested"]),
        delivered: Number(n["delivered"]),
        inFlight: Number(n["in_flight"]),
        stillNeeded: Number(n["planned_need"]),
      };
    });
    const rawUnclear = unclear.get(id) ?? [];
    const unclearText = rawUnclear.map((u) => {
      const d = defs.get(String(u["sku"])) ?? itemDef(String(u["sku"]), null, null, null);
      return `${capitalize(d.name)}: “${String(u["quote"] ?? "")}”. Asked: ${String(u["question"] ?? "")}`;
    });

    // Level of the most urgent item still needed, unclear items included (all items when nothing is open).
    const stillNeeded = (needRows.get(id) ?? []).filter((n) => Number(n["planned_need"]) > 0).map((n) => String(n["sku"]));
    let skus = [...stillNeeded, ...rawUnclear.map((u) => String(u["sku"]))];
    if (!skus.length) skus = (items.get(id) ?? []).map((i) => String(i["sku"]));
    const urgency = skus
      .map((s) => defs.get(s)?.urgency ?? "other")
      .reduce<Urgency>((a, b) => (URGENCY_RANK[b] < URGENCY_RANK[a] ? b : a), "other");

    const x = num(r["x_km"]);
    const y = num(r["y_km"]);
    const note = str(r["location_note"]);
    const place = x !== null && y !== null ? { x, y, said: note ?? `grid ${x.toFixed(1)} ${y.toFixed(1)}` } : undefined;
    const received = iso(r["received_at"]);
    const waitingMin = Math.max(0, Math.floor((now - Date.parse(received)) / 60_000)) || 0;

    const radio: RadioMessage[] = (messages.get(id) ?? []).map((m, i) => ({
      time: hms(m["received_at"]),
      note: i === 0 ? "new request" : `merged into ${id}`,
      text: String(m["text"] ?? ""),
    }));
    const extracted: Extracted[] = [
      { field: "Place", value: place ? (note ? `${note} · ${place.x.toFixed(1)} E, ${place.y.toFixed(1)} N` : `${place.x.toFixed(1)} E, ${place.y.toFixed(1)} N`) : "—", quote: note ?? "not said" },
    ];
    if (Number(r["casualties"]) > 0 || str(r["casualties_quote"])) {
      extracted.push({ field: "Casualties", value: String(r["casualties"] ?? 0), quote: str(r["casualties_quote"]) ?? "" });
    }
    for (const i of items.get(id) ?? []) {
      const d = defs.get(String(i["sku"])) ?? itemDef(String(i["sku"]), null, null, null);
      extracted.push({ field: capitalize(d.name), value: String(i["requested"]), quote: str(i["quote"]) ?? "" });
    }
    for (const u of rawUnclear) {
      const d = defs.get(String(u["sku"])) ?? itemDef(String(u["sku"]), null, null, null);
      extracted.push({ field: capitalize(d.name), value: "?", quote: String(u["quote"] ?? "") });
    }

    const history = (eventsByRequest.get(id) ?? [])
      .map((e) => historyEntry(e, name))
      .filter((h): h is HistoryEntry => h !== null);

    const prop = proposalFor.get(id);
    const proposalText = prop
      ? `${prop.droneId} with ${listOf(prop.items, name) || "no cargo"} · ${prop.spoolTypeId} · ${kmText(Math.round(prop.distanceKm * 10) / 10)}`
      : undefined;

    const last = flights[flights.length - 1];
    const active = flights.some((f) => f.status === "In flight" || f.status === "Overdue");
    const attention: Request["attention"] = flights.some((f) => f.status === "Overdue")
      ? "overdue"
      : state !== "closed" && !active && last?.status === "Lost" ? "lost" : undefined;

    return {
      id,
      sender: str(r["sender"]) ?? "Unknown",
      state,
      urgency,
      casualties: Number(r["casualties"] ?? 0),
      waitingMin,
      received: hms(received),
      ...(place ? { place } : {}),
      ...(attention ? { attention } : {}),
      ...(heldReason ? { held: heldReason } : {}),
      status: statusLine(state, heldReason, flights, str(rawUnclear[0]?.["question"]) ?? str(r["clarification"])),
      ...(proposalText ? { proposal: proposalText } : {}),
      needs,
      unclear: unclearText,
      flights,
      messages: radio,
      extracted,
      history,
    };
  });
}

// --- inbox ---------------------------------------------------------------------------

function readInbox(db: DatabaseSync, senders: Map<string, string>): InboxMessage[] {
  const links = new Map<string, string>();
  for (const l of tryAll(db, "SELECT inbox_id, request_id FROM request_messages ORDER BY rowid")) {
    links.set(String(l["inbox_id"]), String(l["request_id"]));
  }
  return tryAll(db, "SELECT id, text, received_at, status, error FROM inbox ORDER BY id DESC LIMIT 60")
    .reverse()
    .map((m): InboxMessage => {
      const requestId = links.get(String(m["id"]));
      const status = String(m["status"]);
      return {
        time: hms(m["received_at"]),
        sender: (requestId && senders.get(requestId)) || "—",
        text: String(m["text"] ?? ""),
        result:
          status === "failed" ? `Failed: ${str(m["error"]) ?? "could not be read"}`
            : status === "pending" ? "Waiting for intake"
            : requestId ? `Request ${requestId}` : "Done",
        ...(requestId ? { requestId } : {}),
        ...(status === "failed" ? { failed: true } : {}),
      };
    });
}

/** Failed inbox rows, oldest first, at most 50: input of the Recover form (#55). */
function readFailedInbox(db: DatabaseSync): FailedInboxRow[] {
  return tryAll(db, "SELECT id, text, error, received_at FROM inbox WHERE status = 'failed' ORDER BY id LIMIT 50").map((r) => ({
    id: Number(r["id"]),
    text: String(r["text"] ?? ""),
    error: str(r["error"]),
    receivedAt: iso(r["received_at"]),
  }));
}

// --- public API ----------------------------------------------------------------------

/** Maps an open store connection onto a snapshot. */
export function readSnapshot(
  db: DatabaseSync,
  now: number = Date.now(),
  agent: AgentStatus = { roundRunning: false, lastOutput: [] },
): Snapshot {
  const defs = readItems(db);
  const spoolTypes: SpoolTypeRow[] = tryAll(db, "SELECT type_id, length_km FROM spool_types ORDER BY length_km").map((s) => ({
    id: String(s["type_id"]),
    lengthKm: Number(s["length_km"]),
  }));
  const spools = new Map(spoolTypes.map((s) => [s.id, s.lengthKm]));
  const proposals = readOpenProposals(db);
  const requests = readRequests(db, now, proposals, defs, spools);
  const catalog: CatalogItem[] = tryAll(db, "SELECT sku, name, unit FROM items ORDER BY name, sku").map((i) => ({
    sku: String(i["sku"]),
    name: String(i["name"]),
    unit: String(i["unit"]),
  }));
  const drones: DroneRow[] = tryAll(db, "SELECT drone_id, status FROM fleet ORDER BY drone_id").map((d) => ({
    id: String(d["drone_id"]),
    status: String(d["status"]),
  }));
  return {
    source: "store",
    takenAt: new Date(now).toISOString(),
    requests,
    proposals,
    inbox: readInbox(db, new Map(requests.map((r) => [r.id, r.sender]))),
    catalog,
    drones,
    spoolTypes,
    failedInbox: readFailedInbox(db),
    agent,
  };
}

// The single bundled fixture: one fictional shift. All call signs, grid squares and
// quantities are invented. Swap the source in ./source.ts, not this file's consumers.
import type {
  AuditEvent,
  AuditKind,
  Flight,
  InboxBacklog,
  ItemNeed,
  MapFrame,
  ResupplyRequest,
  Snapshot,
} from "./types";

const DAY = "2026-03-14T";
const t = (time: string) => `${DAY}${time}Z`;

const SRC_RADIO = "Radio net log";
const SRC_EXTRACT = "Agent · extraction";
const SRC_RECON = "Agent · reconciliation";
const SRC_OPERATOR = "Operator · JetBrains";
const SRC_SIM = "Flight simulator";

type RawRequest = Omit<
  ResupplyRequest,
  "messages" | "needs" | "unclearItems" | "held" | "heldReason"
> &
  Partial<Pick<ResupplyRequest, "unclearItems" | "held" | "heldReason">>;

const rawRequests: RawRequest[] = [
  {
    id: "R-09",
    sender: "Alder-1",
    status: "closed",
    receivedAt: t("10:58:12"),
    message: {
      id: "M-031",
      receivedAt: t("10:58:12"),
      channel: SRC_RADIO,
      text: "Depot, this is Alder-1. Grid four-three, zero-five, at the footbridge. Request two stretchers. Over.",
    },
    location: { xKm: 4.9, yKm: 2.1, label: "Grid 43-05", source: null },
    items: [{ key: "stretchers", name: "stretchers", singular: "stretcher", requested: 2 }],
    evidence: [
      { field: "Sender", value: "Alder-1", quote: "this is Alder-1" },
      { field: "Location", value: "Grid 43-05", quote: "Grid four-three, zero-five" },
      { field: "Stretchers", value: "2", quote: "two stretchers" },
    ],
    stateNote: "F-04 reported the full quantity dropped. Nothing is outstanding.",
  },
  {
    id: "R-10",
    sender: "Rowan-3",
    status: "open",
    receivedAt: t("11:40:05"),
    message: {
      id: "M-034",
      receivedAt: t("11:40:05"),
      channel: SRC_RADIO,
      text: "Rowan-3 to Depot. We are at grid three-nine, zero-eight, north treeline. Send ten field dressings and two radio batteries. Over.",
    },
    location: { xKm: 1.1, yKm: 4.9, label: "Grid 39-08", source: null },
    items: [
      { key: "dressings", name: "field dressings", singular: "field dressing", requested: 10 },
      { key: "batteries", name: "radio batteries", singular: "radio battery", requested: 2 },
    ],
    evidence: [
      { field: "Sender", value: "Rowan-3", quote: "Rowan-3 to Depot" },
      { field: "Location", value: "Grid 39-08", quote: "grid three-nine, zero-eight" },
      { field: "Field dressings", value: "10", quote: "ten field dressings" },
      { field: "Radio batteries", value: "2", quote: "two radio batteries" },
    ],
    stateNote:
      "F-05 was lost with no drop confirmed, so the request reopened with the full quantity still needed. No replacement flight has been approved.",
    reopened: { at: t("12:41:20"), reason: "Flight F-05 lost" },
  },
  {
    id: "R-11",
    sender: "Hazel-4",
    status: "in_progress",
    receivedAt: t("12:20:10"),
    message: {
      id: "M-036",
      receivedAt: t("12:20:10"),
      channel: SRC_RADIO,
      text: "Hazel-4 calling Depot. Grid four-four, zero-six, east of the ford. Need three splints and eight litres of water. Over.",
    },
    location: { xKm: 5.8, yKm: 3.2, label: "Grid 44-06", source: null },
    items: [
      { key: "splints", name: "splints", singular: "splint", requested: 3 },
      { key: "water", name: "water", singular: "water", unit: "L", requested: 8 },
    ],
    evidence: [
      { field: "Sender", value: "Hazel-4", quote: "Hazel-4 calling Depot" },
      { field: "Location", value: "Grid 44-06", quote: "Grid four-four, zero-six" },
      { field: "Splints", value: "3", quote: "three splints" },
      { field: "Water", value: "8 L", quote: "eight litres of water" },
    ],
    stateNote:
      "F-08 carries the full quantity but its report is overdue. Until a report arrives the outcome is unresolved and the load stays counted as in flight.",
  },
  {
    id: "R-12",
    sender: "Birch-2",
    status: "open",
    receivedAt: t("13:05:20"),
    message: {
      id: "M-038",
      receivedAt: t("13:05:20"),
      channel: SRC_RADIO,
      text: "Birch-2 to Depot. Grid four-one, zero-seven, by the pump house. We need six tourniquets and four litres of water. Over.",
    },
    location: { xKm: 3.0, yKm: 4.0, label: "Grid 41-07", source: null },
    items: [
      { key: "tourniquets", name: "tourniquets", singular: "tourniquet", requested: 6 },
      { key: "water", name: "water", singular: "water", unit: "L", requested: 4 },
    ],
    evidence: [
      { field: "Sender", value: "Birch-2", quote: "Birch-2 to Depot" },
      { field: "Location", value: "Grid 41-07", quote: "Grid four-one, zero-seven" },
      { field: "Tourniquets", value: "6", quote: "six tourniquets" },
      { field: "Water", value: "4 L", quote: "four litres of water" },
    ],
    stateNote:
      "F-07 is marked Delivered, but its report records less than was requested. No follow-up flight has been approved, so the remainder is still needed.",
  },
  {
    id: "R-13",
    sender: "Willow-6",
    status: "needs_clarification",
    receivedAt: t("13:55:02"),
    message: {
      id: "M-040",
      receivedAt: t("13:55:02"),
      channel: SRC_RADIO,
      text: "Willow-6 to Depot. We need five blankets and one stretcher and some water at our position, soonest. Over.",
    },
    location: null,
    unclearItems: [
      {
        key: "water",
        name: "water",
        singular: "water",
        unit: "L",
        quote: "and some water",
        question: "Willow-6, how many litres of water? Over.",
      },
    ],
    items: [
      { key: "blankets", name: "blankets", singular: "blanket", requested: 5 },
      { key: "stretchers", name: "stretchers", singular: "stretcher", requested: 1 },
    ],
    evidence: [
      { field: "Sender", value: "Willow-6", quote: "Willow-6 to Depot" },
      { field: "Location", value: "Not stated", quote: null },
      { field: "Blankets", value: "5", quote: "five blankets" },
      { field: "Stretchers", value: "1", quote: "one stretcher" },
    ],
    stateNote:
      "The message gives no grid position, so no flight can be planned until the sender confirms it.",
    clarification: {
      missingField: "Location",
      draftQuestion:
        "Willow-6, this is Depot. Say your grid position for the blanket and stretcher drop. Over.",
      draftedAt: t("13:55:31"),
    },
  },
  {
    id: "R-14",
    sender: "Aspen-5",
    status: "in_progress",
    receivedAt: t("14:05:11"),
    message: {
      id: "M-041",
      receivedAt: t("14:05:11"),
      channel: SRC_RADIO,
      text: "Depot, Aspen-5. Grid four-four, zero-six, at the ford crossing. Twelve ration packs and two litres of saline. Over.",
    },
    location: { xKm: 6.2, yKm: 2.8, label: "Grid 44-06", source: null },
    items: [
      { key: "rations", name: "ration packs", singular: "ration pack", requested: 12 },
      { key: "saline", name: "saline", singular: "saline", unit: "L", requested: 2 },
    ],
    evidence: [
      { field: "Sender", value: "Aspen-5", quote: "Depot, Aspen-5" },
      { field: "Location", value: "Grid 44-06", quote: "Grid four-four, zero-six" },
      { field: "Ration packs", value: "12", quote: "Twelve ration packs" },
      { field: "Saline", value: "2 L", quote: "two litres of saline" },
    ],
    stateNote: "F-09 is in flight with the full quantity. Its report is not yet due.",
  },
  {
    id: "R-15",
    sender: "Elm-7",
    status: "open",
    receivedAt: t("14:31:08"),
    message: {
      id: "M-043",
      receivedAt: t("14:31:08"),
      channel: SRC_RADIO,
      text: "Elm-7 to Depot. Grid four-zero, zero-four, on the quarry road. Need four tourniquets. Over.",
    },
    location: { xKm: -2.4, yKm: 1.0, label: "Grid 40-04", source: null },
    items: [{ key: "tourniquets", name: "tourniquets", singular: "tourniquet", requested: 4 }],
    evidence: [
      { field: "Sender", value: "Elm-7", quote: "Elm-7 to Depot" },
      { field: "Location", value: "Grid 40-04", quote: "Grid four-zero, zero-four" },
      { field: "Tourniquets", value: "4", quote: "four tourniquets" },
    ],
    held: true,
    heldReason: "waiting for the quarry road to be cleared",
    stateNote:
      "On hold: waiting for the quarry road to be cleared. New request. No flight has been approved yet.",
  },
];

const rawFlights: Omit<Flight, "droneId" | "destination">[] = [
  {
    id: "F-04",
    requestId: "R-09",
    status: "delivered",
    approvedAt: t("11:06:02"),
    launchedAt: t("11:20:00"),
    reportDueAt: t("12:00:00"),
    reportedAt: t("11:52:30"),
    loaded: { stretchers: 2 },
    reported: { stretchers: 2 },
    cause: null,
    reportText: "F-04 report. Drop complete at Alder-1 marker: 2 stretchers. Returning.",
  },
  {
    id: "F-05",
    requestId: "R-10",
    status: "lost",
    approvedAt: t("11:55:18"),
    launchedAt: t("12:10:00"),
    reportDueAt: t("12:50:00"),
    reportedAt: t("12:41:00"),
    loaded: { dressings: 10, batteries: 2 },
    reported: { dressings: 0, batteries: 0 },
    cause: "Telemetry link lost — no drop confirmed",
    reportText:
      "F-05 loss report. Telemetry link lost at 12:26Z on the outbound leg. No drop confirmed. Flight recorded as lost.",
  },
  {
    id: "F-07",
    requestId: "R-12",
    status: "delivered",
    approvedAt: t("13:11:30"),
    launchedAt: t("13:20:00"),
    reportDueAt: t("14:00:00"),
    reportedAt: t("13:48:15"),
    loaded: { tourniquets: 4, water: 2 },
    reported: { tourniquets: 4, water: 2 },
    cause: "Payload limit — 2 tourniquets and 2 L water not carried",
    reportText:
      "F-07 report. Drop complete at Birch-2 marker: 4 tourniquets, 2 litres of water. Payload limit reached at loading; 2 tourniquets and 2 litres of water not carried.",
  },
  {
    id: "F-08",
    requestId: "R-11",
    status: "overdue",
    approvedAt: t("13:18:09"),
    launchedAt: t("13:30:00"),
    reportDueAt: t("14:10:00"),
    reportedAt: null,
    loaded: { splints: 3, water: 8 },
    reported: null,
    cause: null,
    reportText: null,
  },
  {
    id: "F-09",
    requestId: "R-14",
    status: "in_flight",
    approvedAt: t("14:22:40"),
    launchedAt: t("14:30:00"),
    reportDueAt: t("15:00:00"),
    reportedAt: null,
    loaded: { rations: 12, saline: 2 },
    reported: null,
    cause: null,
    reportText: null,
  },
];

const DRONES = ["D-1", "D-2", "D-3"];

const flights: Flight[] = rawFlights.map((flight, index) => {
  const at = rawRequests.find((request) => request.id === flight.requestId)?.location;
  return {
    ...flight,
    droneId: DRONES[index % DRONES.length] ?? null,
    destination: at ? { xKm: at.xKm, yKm: at.yKm } : null,
  };
});

/** Same rules as the store's v_item_needs: delivered = dropped on delivered flights; in flight = loaded on approved, in_flight and overdue flights. */
function needsFor(request: RawRequest): ItemNeed[] {
  const own = flights.filter((flight) => flight.requestId === request.id);
  return request.items.map((item) => {
    let delivered = 0;
    let inFlight = 0;
    for (const flight of own) {
      if (flight.status === "delivered") delivered += flight.reported?.[item.key] ?? 0;
      else if (["approved", "in_flight", "overdue"].includes(flight.status))
        inFlight += flight.loaded[item.key] ?? 0;
    }
    return {
      key: item.key,
      requested: item.requested,
      delivered,
      inFlight,
      confirmedNeed: Math.max(0, item.requested - delivered),
      plannedNeed: Math.max(0, item.requested - delivered - inFlight),
    };
  });
}

const requests: ResupplyRequest[] = rawRequests.map((request) => ({
  ...request,
  messages: [request.message],
  needs: needsFor(request),
  unclearItems: request.unclearItems ?? [],
  held: request.held ?? false,
  heldReason: request.heldReason ?? null,
}));

const map: MapFrame = {
  post: { xKm: 0, yKm: 0 },
  landmarks: [
    { name: "tree_line", xKm: 4.2, yKm: 6.1, note: null },
    { name: "water_tower", xKm: -2, yKm: 3.5, note: null },
    { name: "footbridge", xKm: 4.9, yKm: 2.1, note: null },
  ],
};

type RawEvent = [time: string, requestId: string, kind: AuditKind, source: string, summary: string];

const rawEvents: RawEvent[] = [
  ["10:58:12", "R-09", "message", SRC_RADIO, "Message M-031 received from Alder-1."],
  ["10:58:40", "R-09", "request", SRC_EXTRACT, "Request R-09 created: 2 stretchers at Grid 43-05."],
  [
    "11:06:02",
    "R-09",
    "decision",
    SRC_OPERATOR,
    "Operator approved flight F-04 for R-09 with 2 stretchers.",
  ],
  ["11:20:00", "R-09", "flight", SRC_SIM, "F-04 launched. Report due 12:00Z."],
  ["11:52:30", "R-09", "report", SRC_SIM, "F-04 report: Delivered. 2 stretchers dropped."],
  ["11:52:44", "R-09", "status", SRC_RECON, "R-09 closed: nothing outstanding."],

  ["11:40:05", "R-10", "message", SRC_RADIO, "Message M-034 received from Rowan-3."],
  [
    "11:40:31",
    "R-10",
    "request",
    SRC_EXTRACT,
    "Request R-10 created: 10 field dressings, 2 radio batteries at Grid 39-08.",
  ],
  [
    "11:55:18",
    "R-10",
    "decision",
    SRC_OPERATOR,
    "Operator approved flight F-05 for R-10 with 10 field dressings, 2 radio batteries.",
  ],
  ["12:10:00", "R-10", "flight", SRC_SIM, "F-05 launched. Report due 12:50Z."],
  [
    "12:41:00",
    "R-10",
    "report",
    SRC_SIM,
    "F-05 report: Lost. Telemetry link lost at 12:26Z, no drop confirmed.",
  ],
  [
    "12:41:20",
    "R-10",
    "status",
    SRC_RECON,
    "R-10 reopened after lost flight F-05: 10 field dressings, 2 radio batteries still needed.",
  ],

  ["12:20:10", "R-11", "message", SRC_RADIO, "Message M-036 received from Hazel-4."],
  [
    "12:20:42",
    "R-11",
    "request",
    SRC_EXTRACT,
    "Request R-11 created: 3 splints, 8 L water at Grid 44-06.",
  ],
  [
    "13:18:09",
    "R-11",
    "decision",
    SRC_OPERATOR,
    "Operator approved flight F-08 for R-11 with 3 splints, 8 L water.",
  ],
  ["13:30:00", "R-11", "flight", SRC_SIM, "F-08 launched. Report due 14:10Z."],
  [
    "14:10:00",
    "R-11",
    "status",
    SRC_RECON,
    "F-08 marked Overdue · awaiting report. Outcome unresolved; 3 splints, 8 L water remain in flight.",
  ],

  ["13:05:20", "R-12", "message", SRC_RADIO, "Message M-038 received from Birch-2."],
  [
    "13:05:47",
    "R-12",
    "request",
    SRC_EXTRACT,
    "Request R-12 created: 6 tourniquets, 4 L water at Grid 41-07.",
  ],
  [
    "13:11:30",
    "R-12",
    "decision",
    SRC_OPERATOR,
    "Operator approved flight F-07 for R-12 with 4 tourniquets, 2 L water (payload limit).",
  ],
  ["13:20:00", "R-12", "flight", SRC_SIM, "F-07 launched. Report due 14:00Z."],
  [
    "13:48:15",
    "R-12",
    "report",
    SRC_SIM,
    "F-07 report: Delivered. 4 tourniquets, 2 L water dropped.",
  ],
  [
    "13:48:32",
    "R-12",
    "status",
    SRC_RECON,
    "R-12 remains Open: 2 tourniquets, 2 L water still needed, 0 in flight.",
  ],

  ["13:55:02", "R-13", "message", SRC_RADIO, "Message M-040 received from Willow-6."],
  [
    "13:55:29",
    "R-13",
    "request",
    SRC_EXTRACT,
    "Request R-13 created as Needs clarification: 5 blankets, 1 stretcher, location not stated.",
  ],
  [
    "13:55:31",
    "R-13",
    "clarification",
    SRC_EXTRACT,
    "Draft question prepared for the operator: ask Willow-6 for grid position.",
  ],

  ["14:05:11", "R-14", "message", SRC_RADIO, "Message M-041 received from Aspen-5."],
  [
    "14:05:36",
    "R-14",
    "request",
    SRC_EXTRACT,
    "Request R-14 created: 12 ration packs, 2 L saline at Grid 44-06.",
  ],
  [
    "14:22:40",
    "R-14",
    "decision",
    SRC_OPERATOR,
    "Operator approved flight F-09 for R-14 with 12 ration packs, 2 L saline.",
  ],
  ["14:30:00", "R-14", "flight", SRC_SIM, "F-09 launched. Report due 15:00Z."],

  ["14:31:08", "R-15", "message", SRC_RADIO, "Message M-043 received from Elm-7."],
  [
    "14:31:33",
    "R-15",
    "request",
    SRC_EXTRACT,
    "Request R-15 created: 4 tourniquets at Grid 40-04. Awaiting operator decision.",
  ],
];

function fnv(text: string, seed: number): string {
  let h = seed >>> 0;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

/** Demo stand-in for the agent's hash chain: each event's hash covers the previous one. */
function chain(events: RawEvent[]): AuditEvent[] {
  const ordered = [...events].sort((a, b) => a[0].localeCompare(b[0]));
  let prevHash = "0000000000000000";
  return ordered.map(([time, requestId, kind, source, summary], index) => {
    const id = `E-${String(index + 1).padStart(3, "0")}`;
    const body = `${prevHash}|${id}|${time}|${requestId}|${summary}`;
    const hash = fnv(body, 2166136261) + fnv(body, 0x9e3779b1);
    const event: AuditEvent = { id, requestId, at: t(time), kind, source, summary, prevHash, hash };
    prevHash = hash;
    return event;
  });
}

const inbox: InboxBacklog = {
  pendingCount: 2,
  failedCount: 0,
  pending: [
    {
      id: 101,
      text: "Depot, this is Cedar-8. Need two radio batteries at the old mill. Over.",
      receivedAt: t("14:39:40"),
      attempts: 0,
      error: null,
    },
    {
      id: 102,
      text: "Fir-2 to Depot, bandages... say again, grid unclear. Over.",
      receivedAt: t("14:41:05"),
      attempts: 1,
      error: "model did not answer in time",
    },
  ],
  failed: [],
};

export const SNAPSHOT_TAKEN_AT = t("14:42:10");
export const STALE_LAST_ATTEMPT_AT = t("14:58:40");

export const fixtureSnapshot: Snapshot = {
  takenAt: SNAPSHOT_TAKEN_AT,
  requests,
  flights,
  audit: chain(rawEvents),
  map,
  inbox,
  proposals: [
    {
      id: 41,
      requestId: "R-10",
      at: t("14:40:30"),
      roundId: "round-7",
      attempt: 1,
      droneId: "D-1",
      spoolTypeId: "fiber-10",
      items: { dressings: 10, batteries: 2 },
      scoreTotal: 6.4,
      distanceKm: 5.0,
      cargoKg: 3.2,
      checks: [
        { check: "weight", ok: true, detail: "3.2 kg of 4.0 kg" },
        { check: "battery", ok: false, detail: "needs 38%, drone has 31%" },
        { check: "fiber", ok: true, detail: "5.0 km of 10 km" },
        { check: "drone_ready", ok: true, detail: "D-1 is idle" },
        { check: "place_known", ok: true, detail: "Grid 39-08" },
        { check: "not_held", ok: true, detail: "request is not held" },
        { check: "stock", ok: true, detail: "enough in stock" },
      ],
      card: "R-10 Rowan-3, Grid 39-08, 5.0 km\nD-1 with 10 field dressings and 2 radio batteries\nBattery check failed: needs 38%, drone has 31%.",
    },
  ],
  fleet: [
    { droneId: "D-1", status: "ready" },
    { droneId: "D-2", status: "ready" },
    { droneId: "D-3", status: "maintenance" },
  ],
  spools: [
    { spoolTypeId: "fiber-10", onHand: 4 },
    { spoolTypeId: "fiber-15", onHand: 2 },
    { spoolTypeId: "fiber-5", onHand: 0 },
  ],
};

import type {
  Flight,
  FlightStatus,
  ItemDef,
  RequestStatus,
  RequestedItem,
  ResupplyRequest,
} from "./types";

export const REQUEST_STATUSES: readonly RequestStatus[] = [
  "open",
  "in_progress",
  "needs_clarification",
  "closed",
];

export const STATUS_LABEL: Record<RequestStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  needs_clarification: "Needs clarification",
  closed: "Closed",
};

export const FLIGHT_STATUS_LABEL: Record<FlightStatus, string> = {
  approved: "Approved · not launched",
  in_flight: "In flight",
  delivered: "Delivered",
  // The drone came back with its cargo: nothing was dropped.
  returned: "Returned · nothing delivered",
  // Overdue is not an outcome: the label keeps it visibly unresolved.
  overdue: "Overdue · awaiting report",
  lost: "Lost",
};

export function formatQty(item: ItemDef, quantity: number): string {
  if (item.unit) return `${quantity} ${item.unit} ${item.name}`;
  return `${quantity} ${quantity === 1 ? item.singular : item.name}`;
}

export interface ItemBreakdown {
  item: RequestedItem;
  requested: number;
  delivered: number;
  inFlight: number;
  /** Still to be planned: requested - delivered - in flight (v_item_needs.planned_need). */
  needed: number;
  /** Still needed if what is in the air is lost (v_item_needs.confirmed_need). */
  confirmedNeed: number;
}

/**
 * Reads the request's per item needs, which come from the store's v_item_needs. Nothing is
 * recomputed here, so the dashboard cannot disagree with the agent. An item without a row
 * is shown as fully needed.
 */
export function itemBreakdown(request: ResupplyRequest, _flights?: Flight[]): ItemBreakdown[] {
  return request.items.map((item) => {
    const need = request.needs.find((n) => n.key === item.key);
    return {
      item,
      requested: item.requested,
      delivered: need?.delivered ?? 0,
      inFlight: need?.inFlight ?? 0,
      needed: need?.plannedNeed ?? item.requested,
      confirmedNeed: need?.confirmedNeed ?? item.requested,
    };
  });
}

export function summarize(
  breakdown: ItemBreakdown[],
  field: "needed" | "inFlight" | "delivered",
): string {
  return breakdown
    .filter((line) => line[field] > 0)
    .map((line) => formatQty(line.item, line[field]))
    .join(", ");
}

export function summarizeQuantities(items: ItemDef[], quantities: Record<string, number>): string {
  return items
    .filter((item) => quantities[item.key] !== undefined)
    .map((item) => formatQty(item, quantities[item.key] ?? 0))
    .join(", ");
}

export type Attention = "overdue" | "lost" | "returned" | null;

const LIVE_FLIGHT: readonly FlightStatus[] = ["approved", "in_flight", "overdue"];

/**
 * Overdue wins. A lost or returned flight needs attention while the request is not closed
 * and no flight is currently approved or in the air for it.
 */
export function attentionFor(request: ResupplyRequest, flights: Flight[]): Attention {
  const own = flights.filter((flight) => flight.requestId === request.id);
  if (own.some((flight) => flight.status === "overdue")) return "overdue";
  if (request.reopened) return "lost";
  if (request.status === "closed" || own.some((flight) => LIVE_FLIGHT.includes(flight.status)))
    return null;
  if (own.some((flight) => flight.status === "lost")) return "lost";
  if (own.some((flight) => flight.status === "returned")) return "returned";
  return null;
}

export function statusText(request: ResupplyRequest, attention: Attention, long = false): string {
  const base = STATUS_LABEL[request.status];
  if (attention === "overdue") return `${base} · ${long ? "flight report overdue" : "overdue"}`;
  if (attention === "lost")
    return `${base} · ${long ? "reopened after lost flight" : "lost flight"}`;
  if (attention === "returned")
    return `${base} · ${long ? "flight returned without delivering" : "returned"}`;
  return base;
}

// Times are formatted from the ISO string itself (always UTC) so the server-rendered
// page and the browser show the same text in every time zone.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatTime(iso: string | null): string {
  return iso ? iso.slice(11, 16) : "—";
}

export function formatTimeSec(iso: string | null): string {
  return iso ? iso.slice(11, 19) : "—";
}

export function formatDateTime(iso: string): string {
  const month = MONTHS[Number(iso.slice(5, 7)) - 1] ?? "";
  return `${Number(iso.slice(8, 10))} ${month} ${iso.slice(0, 4)} ${iso.slice(11, 19)}`;
}

export function minutesBetween(fromIso: string, toIso: string): number {
  return Math.max(0, Math.floor((Date.parse(toIso) - Date.parse(fromIso)) / 60000));
}

export function formatAge(minutes: number): string {
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

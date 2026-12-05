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
  in_flight: "In flight",
  delivered: "Delivered",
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
  needed: number;
}

/**
 * Delivered counts only what a Delivered flight's report says was dropped.
 * In flight counts what is loaded on flights with no final report (in flight or overdue).
 * A lost flight counts as neither, so its load is needed again.
 */
export function itemBreakdown(request: ResupplyRequest, flights: Flight[]): ItemBreakdown[] {
  const own = flights.filter((flight) => flight.requestId === request.id);
  return request.items.map((item) => {
    let delivered = 0;
    let inFlight = 0;
    for (const flight of own) {
      if (flight.status === "delivered") delivered += flight.reported?.[item.key] ?? 0;
      else if (flight.status === "in_flight" || flight.status === "overdue")
        inFlight += flight.loaded[item.key] ?? 0;
    }
    const needed = Math.max(0, item.requested - delivered - inFlight);
    return { item, requested: item.requested, delivered, inFlight, needed };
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

export type Attention = "overdue" | "lost" | null;

export function attentionFor(request: ResupplyRequest, flights: Flight[]): Attention {
  if (flights.some((flight) => flight.requestId === request.id && flight.status === "overdue"))
    return "overdue";
  if (request.reopened) return "lost";
  return null;
}

export function statusText(request: ResupplyRequest, attention: Attention, long = false): string {
  const base = STATUS_LABEL[request.status];
  if (attention === "overdue") return `${base} · ${long ? "flight report overdue" : "overdue"}`;
  if (attention === "lost") return `${base} · ${long ? "reopened after lost flight" : "reopened"}`;
  return base;
}

// Times are formatted from the ISO string itself (always UTC) so the server-rendered
// page and the browser show the same text in every time zone.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatTime(iso: string | null): string {
  return iso ? `${iso.slice(11, 16)}Z` : "—";
}

export function formatTimeSec(iso: string | null): string {
  return iso ? `${iso.slice(11, 19)}Z` : "—";
}

export function formatDateTime(iso: string): string {
  const month = MONTHS[Number(iso.slice(5, 7)) - 1] ?? "";
  return `${Number(iso.slice(8, 10))} ${month} ${iso.slice(0, 4)} ${iso.slice(11, 19)}Z`;
}

export function minutesBetween(fromIso: string, toIso: string): number {
  return Math.max(0, Math.floor((Date.parse(toIso) - Date.parse(fromIso)) / 60000));
}

export function formatAge(minutes: number): string {
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

import type { Need, Request, Urgency } from "./types";

// Scoring parameters, same values as data/kb/triage.md (kb_params, urgency_levels).
// The console does not show the score; it only orders the queue by it.
export const KB = {
  urgencyPoints: { life_saving: 100, ammunition: 60, water_food: 30, other: 10 } as Record<Urgency, number>,
  casualtyPoints: 10,
  casualtyCap: 50,
  waitingPointsPerMin: 0.5,
  waitingCap: 60,
};

// Fiber reach per spool: length / slack_factor (data/kb/fleet.md). Battery reach (9.6 km) is longer, so it limits nothing.
export const SPOOL_REACH = [
  { spoolKm: 5, reachKm: 5 / 1.2 },
  { spoolKm: 10, reachKm: 10 / 1.2 },
];

export function score(r: Request): number {
  return (
    KB.urgencyPoints[r.urgency] +
    Math.min(KB.casualtyPoints * r.casualties, KB.casualtyCap) +
    Math.min(KB.waitingPointsPerMin * r.waitingMin, KB.waitingCap)
  );
}

export interface Ranked {
  request: Request;
  rank: number;
}

/** Requests not closed, most urgent first; equal scores: the one received first. */
export function rankQueue(requests: Request[]): Ranked[] {
  return requests
    .filter((r) => r.state !== "closed")
    .sort((a, b) => score(b) - score(a) || b.waitingMin - a.waitingMin)
    .map((request, i) => ({ request, rank: i + 1 }));
}

export function quantity(n: number, need: Need): string {
  return need.unit ? `${n} ${need.unit}` : String(n);
}

/** "1 ammo box", "2 ammo boxes": item names are plural; a single one drops the plural ending. */
function itemName(n: Need, count: number): string {
  const name = n.item.toLowerCase();
  if (count !== 1 || n.unit) return name;
  return name.endsWith("xes") ? name.slice(0, -2) : name.endsWith("s") ? name.slice(0, -1) : name;
}

function list(needs: Need[], pick: (n: Need) => number): string {
  return needs
    .filter((n) => pick(n) > 0)
    .map((n) => `${quantity(pick(n), n)} ${itemName(n, pick(n))}`)
    .join(", ");
}

export function stillNeededText(r: Request): string {
  const text = list(r.needs, (n) => n.stillNeeded);
  if (text) return text;
  return r.unclear.length ? "waiting for a quantity" : "0";
}

export function inFlightText(r: Request): string {
  return list(r.needs, (n) => n.inFlight) || "0";
}

export function distanceKm(r: Request): number | undefined {
  return r.place ? Math.hypot(r.place.x, r.place.y) : undefined;
}

export type QueueFilter = "all" | "attention" | "no_place" | "held";

export const FILTERS: { key: QueueFilter; label: string; test: (r: Request) => boolean }[] = [
  { key: "all", label: "All", test: () => true },
  {
    key: "attention",
    label: "Needs attention",
    test: (r) => !!r.attention || !!r.held || r.state === "needs_clarification",
  },
  { key: "no_place", label: "Without location", test: (r) => !r.place },
  { key: "held", label: "Held", test: (r) => !!r.held },
];

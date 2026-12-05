import type { ReactNode } from "react";
import { StatusGlyph, linkClass } from "./bits";
import { cn } from "@/lib/utils";
import { REQUEST_STATUSES, STATUS_LABEL, attentionFor, statusText } from "@/monitor/derive";
import type { Flight, MapFrame, ResupplyRequest } from "@/monitor/types";

const CELL = 40;
const NO_MAP: MapFrame = { post: { xKm: 0, yKm: 0 }, landmarks: [] };

export interface GridFrame {
  /** West and south edges, whole km on the store's grid. */
  x0: number;
  y0: number;
  /** Side of the square frame in whole km. */
  side: number;
}

/** A square frame, in whole km, that holds every point with at least 1 km of padding. */
export function gridFrame(points: { xKm: number; yKm: number }[]): GridFrame {
  const xs = points.map((point) => point.xKm);
  const ys = points.map((point) => point.yKm);
  const minX = Math.min(...xs) - 1;
  const maxX = Math.max(...xs) + 1;
  const minY = Math.min(...ys) - 1;
  const maxY = Math.max(...ys) + 1;
  const side = Math.max(6, Math.ceil(Math.max(maxX - minX, maxY - minY)));
  const x0 = Math.floor((minX + maxX) / 2 - side / 2);
  const y0 = Math.floor((minY + maxY) / 2 - side / 2);
  // Flooring may cut up to 1 km off the far edge, so grow the side to cover it.
  return { x0, y0, side: Math.max(side, Math.ceil(maxX - x0), Math.ceil(maxY - y0)) };
}

const fmt = (value: number) => (value > 0 ? `+${value}` : String(value));

export function RequestGrid({
  requests,
  flights,
  selectedId,
  onSelect,
  map = NO_MAP,
}: {
  requests: ResupplyRequest[];
  flights: Flight[];
  selectedId: string;
  onSelect: (id: string) => void;
  /** The post and landmarks; without it the post is (0, 0) and no landmarks are drawn. */
  map?: MapFrame;
}) {
  const located = requests.filter((request) => request.location !== null);
  const points = [
    map.post,
    ...map.landmarks,
    ...located.flatMap((request) => (request.location ? [request.location] : [])),
    ...flights.flatMap((flight) => (flight.destination ? [flight.destination] : [])),
  ];
  const { x0, y0, side } = gridFrame(points);
  const size = side * CELL;
  const pctX = (xKm: number) => ((xKm - x0) / side) * 100;
  const pctY = (yKm: number) => ((y0 + side - yKm) / side) * 100;
  const svgX = (xKm: number) => (xKm - x0) * CELL;
  const svgY = (yKm: number) => (y0 + side - yKm) * CELL;
  const step = Math.max(1, Math.ceil(side / 12));
  const postX = Math.round(map.post.xKm);
  const postY = Math.round(map.post.yKm);

  const cells = new Map<string, { x: number; y: number; count: number }>();
  for (const request of located) {
    const loc = request.location;
    if (!loc) continue;
    const cx = Math.floor(loc.xKm);
    const cy = Math.floor(loc.yKm);
    const key = `${cx}:${cy}`;
    const cell = cells.get(key) ?? { x: cx, y: cy, count: 0 };
    cell.count += 1;
    cells.set(key, cell);
  }
  const shared = [...cells.values()].filter((cell) => cell.count > 1);
  const ticks = Array.from({ length: side }, (_, i) => i).filter((i) => i % step === 0);

  return (
    <div
      aria-label="Request map"
      role="group"
      className="flex size-full items-center justify-center p-2"
      style={{ containerType: "size" }}
    >
      <div
        className="relative"
        style={{ width: "min(100cqw, 100cqh)", height: "min(100cqw, 100cqh)" }}
      >
        <svg
          viewBox={`0 0 ${size} ${size}`}
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
          aria-hidden="true"
        >
          <rect width={size} height={size} className="fill-background" />
          {shared.map((cell) => (
            <rect
              key={`${cell.x}:${cell.y}`}
              x={svgX(cell.x)}
              y={svgY(cell.y + 1)}
              width={CELL}
              height={CELL}
              className="fill-secondary"
            />
          ))}
          {Array.from({ length: side + 1 }, (_, i) => (
            <g key={i}>
              <line
                x1={i * CELL}
                x2={i * CELL}
                y1={0}
                y2={size}
                className="stroke-grid-line"
                strokeWidth="1"
                vectorEffect="non-scaling-stroke"
              />
              <line
                y1={i * CELL}
                y2={i * CELL}
                x1={0}
                x2={size}
                className="stroke-grid-line"
                strokeWidth="1"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          ))}
        </svg>

        {ticks.map((i) => (
          <span
            key={`e${i}`}
            aria-hidden="true"
            className="absolute bottom-0 -translate-x-1/2 text-[11px] text-muted-foreground"
            style={{ left: `${((i + 0.5) / side) * 100}%` }}
          >
            {fmt(x0 + i - postX)}
          </span>
        ))}
        {ticks.map((i) => (
          <span
            key={`n${i}`}
            aria-hidden="true"
            className="absolute left-0 -translate-y-1/2 text-[11px] text-muted-foreground"
            style={{ top: `${((side - i - 0.5) / side) * 100}%` }}
          >
            {fmt(y0 + i - postY)}
          </span>
        ))}
        <span
          aria-hidden="true"
          className="absolute top-0 right-0 rounded-sm bg-background/85 px-1 text-[10px] text-muted-foreground"
        >
          km from post: east, north
        </span>
        {shared.map((cell) => (
          <span
            key={`c${cell.x}:${cell.y}`}
            aria-hidden="true"
            className="absolute mt-0.5 ml-0.5 flex h-3.5 w-4 items-center justify-center rounded-sm bg-accent text-[10px] font-semibold text-foreground"
            style={{ left: `${pctX(cell.x)}%`, top: `${pctY(cell.y + 1)}%` }}
          >
            {cell.count}
          </span>
        ))}
        {map.landmarks.map((landmark) => (
          <span
            key={landmark.name}
            aria-hidden="true"
            title={landmark.note ?? landmark.name}
            data-testid="landmark"
            className="absolute flex -translate-x-1/2 -translate-y-1/2 items-center gap-1 text-[10px] text-muted-foreground"
            style={{ left: `${pctX(landmark.xKm)}%`, top: `${pctY(landmark.yKm)}%` }}
          >
            <span className="size-1.5 rotate-45 bg-muted-foreground" />
            {landmark.name}
          </span>
        ))}
        <span
          aria-hidden="true"
          data-testid="post"
          className="absolute flex -translate-y-1/2 items-center gap-1.5 text-[10px] text-muted-foreground"
          style={{
            left: `calc(${pctX(map.post.xKm)}% - 5px)`,
            top: `${pctY(map.post.yKm)}%`,
          }}
        >
          <span className="size-2.5 border border-muted-foreground bg-card" />
          Depot
        </span>

        {located.map((request) => {
          const loc = request.location;
          if (!loc) return null;
          const attention = attentionFor(request, flights);
          const selected = request.id === selectedId;
          return (
            <button
              key={request.id}
              type="button"
              aria-pressed={selected}
              aria-label={`${request.id} ${request.sender}, ${statusText(request, attention)}, ${loc.label}`}
              onClick={() => onSelect(request.id)}
              style={{
                left: `${pctX(loc.xKm)}%`,
                top: `${pctY(loc.yKm)}%`,
              }}
              className={cn(
                "group absolute flex size-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full",
                selected ? "z-10 bg-primary/20 ring-2 ring-primary" : "hover:bg-accent",
              )}
            >
              <StatusGlyph status={request.status} attention={attention} className="size-4" />
              <span
                className={cn(
                  "pointer-events-none absolute left-full ml-0.5 rounded-sm bg-background/85 px-1 text-xs leading-4 font-semibold whitespace-nowrap",
                  selected ? "text-primary" : "text-foreground",
                )}
              >
                {request.id}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Status shapes and map marks, always visible on the map. */
export function MapLegend() {
  return (
    <ul
      aria-label="Legend"
      className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs text-muted-foreground"
    >
      {REQUEST_STATUSES.map((status) => (
        <LegendItem key={status} label={STATUS_LABEL[status]}>
          <StatusGlyph status={status} className="size-3" />
        </LegendItem>
      ))}
      <LegendItem label="Lost / overdue">
        <span className="size-2 rounded-full bg-destructive" />
      </LegendItem>
      <LegendItem label="Selected">
        <span className="size-3 rounded-full ring-2 ring-primary ring-inset" />
      </LegendItem>
      <LegendItem label="Shared cell">
        <span className="flex h-3.5 w-4 items-center justify-center rounded-sm bg-accent text-xs font-semibold text-foreground">
          2
        </span>
      </LegendItem>
      <LegendItem label="Depot">
        <span className="size-2.5 border border-muted-foreground bg-card" />
      </LegendItem>
    </ul>
  );
}

/** One legend row: the mark in a fixed-width slot so every label starts at the same x. */
function LegendItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <li className="flex items-center gap-1.5">
      <span className="flex w-4 shrink-0 items-center justify-center" aria-hidden="true">
        {children}
      </span>
      {label}
    </li>
  );
}

/** Requests the map cannot place, as a pickable list. */
export function UnlocatedList({
  requests,
  selectedId,
  onSelect,
}: {
  requests: ResupplyRequest[];
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  return (
    <ul className="flex flex-col gap-1">
      {requests.map((request) => {
        const selected = request.id === selectedId;
        return (
          <li key={request.id}>
            <button
              type="button"
              aria-pressed={selected}
              onClick={() => onSelect(request.id)}
              className={cn(
                "flex h-9 w-full items-center gap-2 rounded-sm border px-2 text-left text-xs",
                selected ? "border-primary bg-primary/15" : "border-border hover:bg-accent",
              )}
            >
              <StatusGlyph status={request.status} />
              <span className={cn(linkClass, "text-sm")}>{request.id}</span>
              <span className="truncate">{request.sender}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

import type { ReactNode } from "react";
import { StatusGlyph, linkClass } from "./bits";
import { cn } from "@/lib/utils";
import { REQUEST_STATUSES, STATUS_LABEL, attentionFor, statusText } from "@/monitor/derive";
import type { Flight, MapFrame, ResupplyRequest } from "@/monitor/types";

// Local kilometre grid around the post, as the store keeps it. Drawn locally, no map tiles.
const CELL = 60;
const PAD_LEFT = 28;
const PAD_TOP = 8;
const PAD_RIGHT = 8;
const PAD_BOTTOM = 22;
// The map never shrinks below the original sketch: 8 km east by 6 km north.
const MIN_COLS = 8;
const MIN_ROWS = 6;
const NO_MAP: MapFrame = { post: { xKm: 0, yKm: 0 }, landmarks: [] };

export interface GridFrame {
  /** West and south edges, whole km on the store's grid. */
  x0: number;
  y0: number;
  /** Width and height in whole km. */
  cols: number;
  rows: number;
}

/** A frame, in whole km, that holds every point with at least 1 km of padding. */
export function gridFrame(points: { xKm: number; yKm: number }[]): GridFrame {
  const xs = points.map((point) => point.xKm);
  const ys = points.map((point) => point.yKm);
  const minX = Math.min(...xs) - 1;
  const maxX = Math.max(...xs) + 1;
  const minY = Math.min(...ys) - 1;
  const maxY = Math.max(...ys) + 1;
  const cols = Math.max(MIN_COLS, Math.ceil(maxX - minX));
  const rows = Math.max(MIN_ROWS, Math.ceil(maxY - minY));
  const x0 = Math.floor((minX + maxX) / 2 - cols / 2);
  const y0 = Math.floor((minY + maxY) / 2 - rows / 2);
  // Flooring may cut up to 1 km off the far edge, so grow the frame to cover it.
  return {
    x0,
    y0,
    cols: Math.max(cols, Math.ceil(maxX - x0)),
    rows: Math.max(rows, Math.ceil(maxY - y0)),
  };
}

const pad2 = (value: number): string =>
  value < 0 ? `-${pad2(-value)}` : String(value).padStart(2, "0");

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
  /** The post; without it the post is (0, 0). */
  map?: MapFrame;
}) {
  const located = requests.filter((request) => request.location !== null);
  const points = [
    map.post,
    ...located.flatMap((request) => (request.location ? [request.location] : [])),
    ...flights.flatMap((flight) => (flight.destination ? [flight.destination] : [])),
  ];
  const { x0, y0, cols, rows } = gridFrame(points);
  const width = PAD_LEFT + cols * CELL + PAD_RIGHT;
  const height = PAD_TOP + rows * CELL + PAD_BOTTOM;
  const x = (xKm: number) => PAD_LEFT + (xKm - x0) * CELL;
  const y = (yKm: number) => PAD_TOP + (y0 + rows - yKm) * CELL;
  // The map stretches to fill its box, so HTML overlays are placed in percent of the viewBox.
  const left = (px: number) => `${(px / width) * 100}%`;
  const top = (px: number) => `${(px / height) * 100}%`;
  // Schematic stream and track, for orientation only, drawn relative to the post.
  const sx = (dx: number) => x(map.post.xKm + dx);
  const sy = (dy: number) => y(map.post.yKm + dy);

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
  // Requests at the very same spot (one landmark) are fanned out downwards so each stays clickable.
  const stackIndex = new Map<string, number>();
  const spots = new Map<string, number>();
  for (const request of located) {
    const loc = request.location;
    if (!loc) continue;
    const spot = `${loc.xKm}:${loc.yKm}`;
    const index = spots.get(spot) ?? 0;
    stackIndex.set(request.id, index);
    spots.set(spot, index + 1);
  }

  return (
    <div aria-label="Request map" role="group" className="size-full p-2">
      <div className="relative size-full">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
          aria-hidden="true"
        >
          <defs>
            <clipPath id="request-grid-frame">
              <rect x={x(x0)} y={y(y0 + rows)} width={cols * CELL} height={rows * CELL} />
            </clipPath>
          </defs>
          <rect
            x={x(x0)}
            y={y(y0 + rows)}
            width={cols * CELL}
            height={rows * CELL}
            className="fill-background"
          />
          {shared.map((cell) => (
            <rect
              key={`${cell.x}:${cell.y}`}
              x={x(cell.x)}
              y={y(cell.y + 1)}
              width={CELL}
              height={CELL}
              className="fill-secondary"
            />
          ))}
          <g clipPath="url(#request-grid-frame)">
            <path
              d={`M${sx(6.4)} ${sy(5.5)} C${sx(6.1)} ${sy(4.1)}, ${sx(6.4)} ${sy(3.4)}, ${sx(6)} ${sy(2.95)} S${sx(4.9)} ${sy(1.9)}, ${sx(5)} ${sy(1.1)} S${sx(4.6)} ${sy(0.1)}, ${sx(4.7)} ${sy(-0.5)}`}
              className="fill-none stroke-info/35"
              strokeWidth="3"
              vectorEffect="non-scaling-stroke"
            />
            <path
              d={`M${sx(0)} ${sy(0)} L${sx(1.95)} ${sy(1)} L${sx(3)} ${sy(4)} M${sx(1.95)} ${sy(1)} L${sx(4.85)} ${sy(2.1)} L${sx(6)} ${sy(2.95)}`}
              className="fill-none stroke-muted-foreground/45"
              strokeWidth="1.2"
              strokeDasharray="5 4"
              vectorEffect="non-scaling-stroke"
            />
          </g>
          {Array.from({ length: cols + 1 }, (_, i) => (
            <line
              key={`v${i}`}
              x1={x(x0 + i)}
              x2={x(x0 + i)}
              y1={y(y0 + rows)}
              y2={y(y0)}
              className="stroke-grid-line"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {Array.from({ length: rows + 1 }, (_, i) => (
            <line
              key={`h${i}`}
              y1={y(y0 + i)}
              y2={y(y0 + i)}
              x1={x(x0)}
              x2={x(x0 + cols)}
              className="stroke-grid-line"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </svg>

        {Array.from({ length: cols }, (_, i) => (
          <span
            key={`e${i}`}
            aria-hidden="true"
            className="absolute bottom-0 -translate-x-1/2 text-[11px] text-muted-foreground"
            style={{ left: left(x(x0 + i + 0.5)) }}
          >
            {pad2(x0 + i)}
          </span>
        ))}
        {Array.from({ length: rows }, (_, i) => (
          <span
            key={`n${i}`}
            aria-hidden="true"
            className="absolute left-0 -translate-y-1/2 text-[11px] text-muted-foreground"
            style={{ top: top(y(y0 + i + 0.5)) }}
          >
            {pad2(y0 + i)}
          </span>
        ))}
        {shared.map((cell) => (
          <span
            key={`c${cell.x}:${cell.y}`}
            aria-hidden="true"
            className="absolute mt-0.5 ml-0.5 flex h-3.5 w-4 items-center justify-center rounded-sm bg-accent text-[10px] font-semibold text-foreground"
            style={{ left: left(x(cell.x)), top: top(y(cell.y + 1)) }}
          >
            {cell.count}
          </span>
        ))}
        <span
          aria-hidden="true"
          data-testid="post"
          className="absolute flex -translate-y-1/2 items-center gap-1.5 text-[10px] text-muted-foreground"
          style={{ left: `calc(${left(x(map.post.xKm))} - 5px)`, top: top(y(map.post.yKm)) }}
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
                left: left(x(loc.xKm)),
                top: stackIndex.get(request.id)
                  ? `calc(${top(y(loc.yKm))} + ${(stackIndex.get(request.id) ?? 0) * 28}px)`
                  : top(y(loc.yKm)),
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
      <LegendItem label="Returned">
        <span className="size-2 rounded-full bg-warning" />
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

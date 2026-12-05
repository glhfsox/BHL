import type { ReactNode } from "react";
import { StatusGlyph, linkClass } from "./bits";
import { cn } from "@/lib/utils";
import { REQUEST_STATUSES, STATUS_LABEL, attentionFor, statusText } from "@/monitor/derive";
import type { Flight, ResupplyRequest } from "@/monitor/types";

// Fictional kilometre grid: eastings 38–45, northings 03–08. Drawn locally, no map tiles.
const E_MIN = 38;
const E_COUNT = 8;
const N_MIN = 3;
const N_COUNT = 6;
const CELL = 60;
const PAD_LEFT = 28;
const PAD_TOP = 8;
const PAD_RIGHT = 8;
const PAD_BOTTOM = 22;
const WIDTH = PAD_LEFT + E_COUNT * CELL + PAD_RIGHT;
const HEIGHT = PAD_TOP + N_COUNT * CELL + PAD_BOTTOM;

const x = (easting: number) => PAD_LEFT + (easting - E_MIN) * CELL;
const y = (northing: number) => PAD_TOP + (N_MIN + N_COUNT - northing) * CELL;
const pad2 = (value: number) => String(value).padStart(2, "0");
// The map stretches to fill its box, so HTML overlays are placed in percent of the viewBox.
const left = (px: number) => `${(px / WIDTH) * 100}%`;
const top = (px: number) => `${(px / HEIGHT) * 100}%`;

export function RequestGrid({
  requests,
  flights,
  selectedId,
  onSelect,
}: {
  requests: ResupplyRequest[];
  flights: Flight[];
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const located = requests.filter((request) => request.location !== null);

  const cells = new Map<string, { easting: number; northing: number; count: number }>();
  for (const request of located) {
    const loc = request.location;
    if (!loc) continue;
    const key = `${loc.easting}-${loc.northing}`;
    const cell = cells.get(key) ?? { easting: loc.easting, northing: loc.northing, count: 0 };
    cell.count += 1;
    cells.set(key, cell);
  }
  const shared = [...cells.values()].filter((cell) => cell.count > 1);

  return (
    <div aria-label="Request map" role="group" className="size-full p-2">
      <div className="relative size-full">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
          aria-hidden="true"
        >
          <rect
            x={x(E_MIN)}
            y={y(N_MIN + N_COUNT)}
            width={E_COUNT * CELL}
            height={N_COUNT * CELL}
            className="fill-background"
          />
          {shared.map((cell) => (
            <rect
              key={`${cell.easting}-${cell.northing}`}
              x={x(cell.easting)}
              y={y(cell.northing + 1)}
              width={CELL}
              height={CELL}
              className="fill-secondary"
            />
          ))}
          {/* Schematic stream and track, for orientation only */}
          <path
            d={`M${x(44.9)} ${y(9)} C${x(44.6)} ${y(7.6)}, ${x(44.9)} ${y(6.9)}, ${x(44.5)} ${y(6.45)} S${x(43.4)} ${y(5.4)}, ${x(43.5)} ${y(4.6)} S${x(43.1)} ${y(3.6)}, ${x(43.2)} ${y(3)}`}
            className="fill-none stroke-info/35"
            strokeWidth="3"
            vectorEffect="non-scaling-stroke"
          />
          <path
            d={`M${x(38.5)} ${y(3.5)} L${x(40.45)} ${y(4.5)} L${x(41.5)} ${y(7.5)} M${x(40.45)} ${y(4.5)} L${x(43.35)} ${y(5.6)} L${x(44.5)} ${y(6.45)}`}
            className="fill-none stroke-muted-foreground/45"
            strokeWidth="1.2"
            strokeDasharray="5 4"
            vectorEffect="non-scaling-stroke"
          />
          {Array.from({ length: E_COUNT + 1 }, (_, i) => (
            <line
              key={`v${i}`}
              x1={x(E_MIN + i)}
              x2={x(E_MIN + i)}
              y1={y(N_MIN + N_COUNT)}
              y2={y(N_MIN)}
              className="stroke-grid-line"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {Array.from({ length: N_COUNT + 1 }, (_, i) => (
            <line
              key={`h${i}`}
              y1={y(N_MIN + i)}
              y2={y(N_MIN + i)}
              x1={x(E_MIN)}
              x2={x(E_MIN + E_COUNT)}
              className="stroke-grid-line"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </svg>

        {Array.from({ length: E_COUNT }, (_, i) => (
          <span
            key={`e${i}`}
            aria-hidden="true"
            className="absolute bottom-0 -translate-x-1/2 text-[11px] text-muted-foreground"
            style={{ left: left(x(E_MIN + i + 0.5)) }}
          >
            {pad2(E_MIN + i)}
          </span>
        ))}
        {Array.from({ length: N_COUNT }, (_, i) => (
          <span
            key={`n${i}`}
            aria-hidden="true"
            className="absolute left-0 -translate-y-1/2 text-[11px] text-muted-foreground"
            style={{ top: top(y(N_MIN + i + 0.5)) }}
          >
            {pad2(N_MIN + i)}
          </span>
        ))}
        {shared.map((cell) => (
          <span
            key={`c${cell.easting}-${cell.northing}`}
            aria-hidden="true"
            className="absolute mt-0.5 ml-0.5 flex h-3.5 w-4 items-center justify-center rounded-sm bg-accent text-[10px] font-semibold text-foreground"
            style={{ left: left(x(cell.easting)), top: top(y(cell.northing + 1)) }}
          >
            {cell.count}
          </span>
        ))}
        <span
          aria-hidden="true"
          className="absolute flex -translate-y-1/2 items-center gap-1.5 text-[10px] text-muted-foreground"
          style={{ left: `calc(${left(x(38.5))} - 5px)`, top: top(y(3.5)) }}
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
                left: left(x(loc.easting + loc.dx)),
                top: top(y(loc.northing + loc.dy)),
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

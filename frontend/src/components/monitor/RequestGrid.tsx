import { PanelHeader, StatusGlyph } from "./bits";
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
  const unlocated = requests.filter((request) => request.location === null);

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
    <section
      id="grid"
      aria-label="Request grid"
      className="flex min-h-0 min-w-0 scroll-mt-12 flex-col bg-card"
    >
      <PanelHeader title="Grid">
        <span className="truncate text-[11px] text-muted-foreground">Fictional · 1 km cells</span>
      </PanelHeader>
      <div className="min-h-0 flex-1 overflow-auto p-3">
        <div
          className="relative mx-auto w-full max-w-[560px]"
          style={{ aspectRatio: `${WIDTH} / ${HEIGHT}` }}
        >
          <svg
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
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
            />
            <path
              d={`M${x(38.5)} ${y(3.5)} L${x(40.45)} ${y(4.5)} L${x(41.5)} ${y(7.5)} M${x(40.45)} ${y(4.5)} L${x(43.35)} ${y(5.6)} L${x(44.5)} ${y(6.45)}`}
              className="fill-none stroke-muted-foreground/45"
              strokeWidth="1.2"
              strokeDasharray="5 4"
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
              />
            ))}
            {Array.from({ length: E_COUNT }, (_, i) => (
              <text
                key={`e${i}`}
                x={x(E_MIN + i + 0.5)}
                y={HEIGHT - 6}
                textAnchor="middle"
                className="fill-muted-foreground text-[11px]"
              >
                {pad2(E_MIN + i)}
              </text>
            ))}
            {Array.from({ length: N_COUNT }, (_, i) => (
              <text
                key={`n${i}`}
                x={PAD_LEFT - 8}
                y={y(N_MIN + i + 0.5) + 4}
                textAnchor="end"
                className="fill-muted-foreground text-[11px]"
              >
                {pad2(N_MIN + i)}
              </text>
            ))}
            {/* Depot */}
            <rect
              x={x(38.5) - 5}
              y={y(3.5) - 5}
              width="10"
              height="10"
              className="fill-card stroke-muted-foreground"
              strokeWidth="1.2"
            />
            <text x={x(38.5) + 9} y={y(3.5) + 4} className="fill-muted-foreground text-[10px]">
              Depot
            </text>
            {shared.map((cell) => (
              <g key={`c${cell.easting}-${cell.northing}`}>
                <rect
                  x={x(cell.easting) + 2}
                  y={y(cell.northing + 1) + 2}
                  width="15"
                  height="13"
                  rx="2"
                  className="fill-accent"
                />
                <text
                  x={x(cell.easting) + 9.5}
                  y={y(cell.northing + 1) + 12}
                  textAnchor="middle"
                  className="fill-foreground text-[10px] font-semibold"
                >
                  {cell.count}
                </text>
              </g>
            ))}
          </svg>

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
                  left: `${(x(loc.easting + loc.dx) / WIDTH) * 100}%`,
                  top: `${(y(loc.northing + loc.dy) / HEIGHT) * 100}%`,
                }}
                className={cn(
                  "group absolute flex size-[22px] -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full",
                  selected ? "z-10 bg-primary/20 ring-2 ring-primary" : "hover:bg-accent",
                )}
              >
                <StatusGlyph status={request.status} attention={attention} />
                <span
                  className={cn(
                    "pointer-events-none absolute left-full ml-0.5 rounded-[2px] bg-background/80 px-0.5 text-[10px] leading-3 font-medium whitespace-nowrap",
                    selected ? "text-primary" : "text-foreground",
                  )}
                >
                  {request.id}
                </span>
              </button>
            );
          })}
        </div>

        <details className="mt-3 border-t border-border pt-2">
          <summary className="w-fit cursor-pointer text-xs font-medium">Legend</summary>
          <ul
            aria-label="Legend"
            className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground"
          >
            {REQUEST_STATUSES.map((status) => (
              <li key={status} className="flex items-center gap-1">
                <StatusGlyph status={status} className="size-3" />
                {STATUS_LABEL[status]}
              </li>
            ))}
            <li className="flex items-center gap-1">
              <span className="size-2 rounded-full bg-destructive" aria-hidden="true" />
              Lost / overdue
            </li>
            <li className="flex items-center gap-1">
              <span
                className="size-3 rounded-full ring-2 ring-primary ring-inset"
                aria-hidden="true"
              />
              Selected
            </li>
            <li className="flex items-center gap-1">
              <span
                className="flex h-3.5 w-4 items-center justify-center rounded-[2px] bg-accent text-[10px] font-semibold text-foreground"
                aria-hidden="true"
              >
                2
              </span>
              Shared cell
            </li>
          </ul>
        </details>

        {unlocated.length > 0 && (
          <div className="mt-2 border-t border-border pt-2">
            <ul className="flex flex-col gap-1">
              {unlocated.map((request) => {
                const selected = request.id === selectedId;
                return (
                  <li key={request.id}>
                    <button
                      type="button"
                      aria-pressed={selected}
                      onClick={() => onSelect(request.id)}
                      className={cn(
                        "flex h-[26px] w-full items-center gap-2 rounded-[3px] border px-2 text-left text-[12px]",
                        selected ? "border-primary bg-primary/15" : "border-border hover:bg-accent",
                      )}
                    >
                      <StatusGlyph status={request.status} />
                      <span className="text-[13px] font-semibold underline decoration-foreground/40 underline-offset-2">
                        {request.id}
                      </span>
                      <span>{request.sender}</span>
                      <span className="ml-auto whitespace-nowrap text-warning">
                        Unconfirmed location
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}

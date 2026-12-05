import type { ReactNode } from "react";

import { StatusGlyph, linkClass, statusTextClass } from "./bits";
import { MapLegend, UnlocatedList } from "./RequestGrid";
import { cn } from "@/lib/utils";
import { attentionFor, itemBreakdown, statusText, summarize } from "@/monitor/derive";
import type { ResupplyRequest, Snapshot } from "@/monitor/types";

const CARD = "pointer-events-auto rounded-md border border-border bg-card/95 shadow-md";

/** Floating cards over the full-window map. Positioned by the caller's `relative` box. */
export function MapOverlays({
  snapshot,
  selected,
  onSelect,
  onShowClarifications,
  onJump,
}: {
  snapshot: Snapshot;
  selected: ResupplyRequest;
  onSelect: (id: string) => void;
  onShowClarifications: () => void;
  onJump: (section: "details" | "records") => void;
}) {
  const { requests, flights } = snapshot;
  const unlocated = requests.filter((request) => request.location === null);
  const clarification = requests.filter((request) => request.status === "needs_clarification");
  const overdue = requests.filter((request) => attentionFor(request, flights) === "overdue");
  const lost = requests.filter((request) => attentionFor(request, flights) === "lost");

  const attention = attentionFor(selected, flights);
  const breakdown = itemBreakdown(selected, flights);
  const needed = summarize(breakdown, "needed");
  const inFlight = summarize(breakdown, "inFlight");

  return (
    <div className="pointer-events-none absolute inset-0 flex flex-col justify-between gap-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className={cn(CARD, "flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5")}>
          <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Needs attention
          </span>
          <AttentionButton
            count={clarification.length}
            label="need clarification"
            glyph={<StatusGlyph status="needs_clarification" />}
            onClick={onShowClarifications}
          />
          <AttentionButton
            count={overdue.length}
            label="overdue"
            glyph={<span className="size-2 rounded-full bg-destructive" />}
            onClick={() => overdue[0] && onSelect(overdue[0].id)}
          />
          <AttentionButton
            count={lost.length}
            label="lost"
            glyph={<span className="size-2 rounded-full bg-destructive" />}
            onClick={() => lost[0] && onSelect(lost[0].id)}
          />
        </div>

        {unlocated.length > 0 && (
          <details className={cn(CARD, "w-72 max-w-full px-4 py-2.5")}>
            <summary className="cursor-pointer text-sm font-semibold text-warning">
              {unlocated.length} without location
            </summary>
            <div className="mt-2">
              <UnlocatedList requests={unlocated} selectedId={selected.id} onSelect={onSelect} />
            </div>
          </details>
        )}
      </div>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <section aria-label="Selected request" className={cn(CARD, "w-80 max-w-full px-4 py-3")}>
          <p className="font-display truncate text-lg font-bold">
            {selected.id} <span className="text-muted-foreground">/</span> {selected.sender}
          </p>
          <p
            className={cn(
              "mt-1 flex items-center gap-1.5 font-medium",
              statusTextClass(selected.status, attention),
            )}
          >
            <StatusGlyph status={selected.status} attention={attention} />
            <span className="truncate">{statusText(selected, attention, true)}</span>
          </p>
          <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
            <dt className="text-muted-foreground">Still needed</dt>
            <dd className="truncate font-semibold">{needed || "0"}</dd>
            <dt className="text-muted-foreground">In flight</dt>
            <dd className="truncate font-semibold">{inFlight || "0"}</dd>
            <dt className="text-muted-foreground">Location</dt>
            <dd className={cn("truncate", !selected.location && "text-warning")}>
              {selected.location?.label ?? "Unconfirmed"}
            </dd>
          </dl>
          <div className="mt-3 flex gap-4">
            <button type="button" className={linkClass} onClick={() => onJump("details")}>
              Details ↓
            </button>
            <button type="button" className={linkClass} onClick={() => onJump("records")}>
              Flights & audit ↓
            </button>
          </div>
        </section>

        <div className={cn(CARD, "hidden px-4 py-3 md:block")}>
          <MapLegend />
        </div>
        <details className={cn(CARD, "px-4 py-2.5 md:hidden")}>
          <summary className="cursor-pointer text-sm font-semibold">Legend</summary>
          <div className="mt-2">
            <MapLegend />
          </div>
        </details>
      </div>
    </div>
  );
}

function AttentionButton({
  count,
  label,
  glyph,
  onClick,
}: {
  count: number;
  label: string;
  glyph: ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={count === 0}
      onClick={onClick}
      className={cn(
        "flex items-center gap-1.5 text-sm disabled:cursor-default disabled:text-muted-foreground disabled:no-underline",
        count > 0 && linkClass,
      )}
    >
      <span aria-hidden="true" className="flex size-3.5 items-center justify-center">
        {glyph}
      </span>
      <span className="text-base font-bold">{count}</span> {label}
    </button>
  );
}

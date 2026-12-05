import { useState, type ReactNode } from "react";

import { StatusGlyph, linkClass } from "./bits";
import { MapLegend, UnlocatedList } from "./RequestGrid";
import { cn } from "@/lib/utils";
import { attentionFor } from "@/monitor/derive";
import type { ResupplyRequest, Snapshot } from "@/monitor/types";

const CARD = "pointer-events-auto rounded-md border border-border bg-card/95 shadow-md";

/** Header bar above the map: counts that need an operator, plus a slot on the right. */
export function AttentionHeader({
  snapshot,
  onSelect,
  onShowClarifications,
  children,
}: {
  snapshot: Snapshot;
  onSelect: (id: string) => void;
  onShowClarifications: () => void;
  children?: ReactNode;
}) {
  const { requests, flights } = snapshot;
  const clarification = requests.filter((request) => request.status === "needs_clarification");
  const overdue = requests.filter((request) => attentionFor(request, flights) === "overdue");
  const lost = requests.filter((request) => attentionFor(request, flights) === "lost");
  const returned = requests.filter((request) => attentionFor(request, flights) === "returned");
  const held = requests.filter((request) => request.held);

  return (
    <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-border bg-card px-4 py-2">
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
      <AttentionButton
        count={returned.length}
        label="returned"
        glyph={<span className="size-2 rounded-full bg-warning" />}
        onClick={() => returned[0] && onSelect(returned[0].id)}
      />
      <AttentionButton
        count={held.length}
        label="held"
        glyph={<span className="size-2 rounded-full border border-muted-foreground" />}
        onClick={() => held[0] && onSelect(held[0].id)}
      />
      {children && <div className="ml-auto">{children}</div>}
    </header>
  );
}

/** Unlocated requests and the legend, floating in the map's bottom-right corner. */
export function MapCorner({
  snapshot,
  selected,
  onSelect,
}: {
  snapshot: Snapshot;
  selected: ResupplyRequest;
  onSelect: (id: string) => void;
}) {
  const unlocated = snapshot.requests.filter((request) => request.location === null);
  const [legendOpen, setLegendOpen] = useState(true);

  return (
    <div className="pointer-events-none absolute right-4 bottom-12 flex w-72 max-w-[calc(100%-2rem)] flex-col gap-2">
      <details
        open={legendOpen}
        onToggle={(event) => setLegendOpen(event.currentTarget.open)}
        className={cn(CARD, "px-4 py-2.5")}
      >
        <summary className="cursor-pointer text-sm font-semibold">Legend</summary>
        <div className="mt-2">
          <MapLegend />
        </div>
      </details>
      {unlocated.length > 0 && (
        // The list opens beside the card at the card's exact size, so neither card moves.
        <details className={cn(CARD, "relative px-4 py-2.5")}>
          <summary className="cursor-pointer text-sm font-semibold text-warning">
            {unlocated.length} without location
          </summary>
          <div
            className={cn(
              CARD,
              "absolute -right-px bottom-[calc(100%+0.5rem+1px)] max-h-48 w-[calc(100%+2px)] overflow-auto p-2",
              "md:right-[calc(100%+0.5rem+1px)] md:-bottom-px",
            )}
          >
            <UnlocatedList requests={unlocated} selectedId={selected.id} onSelect={onSelect} />
          </div>
        </details>
      )}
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

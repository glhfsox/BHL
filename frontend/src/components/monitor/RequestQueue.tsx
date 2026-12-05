import { useEffect, useRef, type KeyboardEvent } from "react";

import { HeldBadge, PanelHeader, StatusGlyph, statusTextClass } from "./bits";
import { cn } from "@/lib/utils";
import {
  REQUEST_STATUSES,
  STATUS_LABEL,
  attentionFor,
  formatAge,
  itemBreakdown,
  minutesBetween,
  statusText,
  summarize,
} from "@/monitor/derive";
import type { Flight, ResupplyRequest, Snapshot } from "@/monitor/types";

export function outstandingText(request: ResupplyRequest, flights: Flight[]): string {
  const breakdown = itemBreakdown(request, flights);
  const needed = summarize(breakdown, "needed");
  const inFlight = summarize(breakdown, "inFlight");
  if (needed && inFlight) return `${needed} · in flight: ${inFlight}`;
  if (needed) return needed;
  if (inFlight) return `In flight: ${inFlight}`;
  return "None";
}

/** Status filters plus two cross-cutting ones: needs attention (red dot) and held. */
export const QUEUE_FILTER_VALUES: readonly string[] = [
  "all",
  "attention",
  "held",
  ...REQUEST_STATUSES,
];

export function matchesFilter(
  request: ResupplyRequest,
  flights: Flight[],
  filter: string,
): boolean {
  if (filter === "all") return true;
  if (filter === "held") return request.held;
  if (filter === "attention") return attentionFor(request, flights) !== null;
  return request.status === filter;
}

export function RequestQueue({
  snapshot,
  selectedId,
  query,
  statusFilter,
  onQuery,
  onStatusFilter,
  onSelect,
}: {
  snapshot: Snapshot;
  selectedId: string;
  query: string;
  statusFilter: string;
  onQuery: (value: string) => void;
  onStatusFilter: (value: string) => void;
  onSelect: (id: string, reveal: boolean) => void;
}) {
  const { requests, flights } = snapshot;
  const needle = query.trim().toLowerCase();
  const visible = requests.filter(
    (request) =>
      matchesFilter(request, flights, statusFilter) &&
      (needle === "" ||
        request.id.toLowerCase().includes(needle) ||
        request.sender.toLowerCase().includes(needle)),
  );
  const tabStopId = visible.some((request) => request.id === selectedId)
    ? selectedId
    : visible[0]?.id;

  const bodyRef = useRef<HTMLDivElement>(null);
  const focusAfterSelect = useRef(false);

  // Keep the selected row in view inside the queue's own scroll area (never scrolls the page).
  useEffect(() => {
    const body = bodyRef.current;
    const row = body?.querySelector<HTMLElement>(`[data-request-id="${selectedId}"]`);
    const header = body?.querySelector("thead");
    if (!body || !row || !header) return;

    const bounds = body.getBoundingClientRect();
    const rowBounds = row.getBoundingClientRect();
    const visibleTop = header.getBoundingClientRect().bottom;
    const visibleBottom = bounds.top + body.clientTop + body.clientHeight;
    if (rowBounds.top < visibleTop) body.scrollTop -= visibleTop - rowBounds.top;
    else if (rowBounds.bottom > visibleBottom) body.scrollTop += rowBounds.bottom - visibleBottom;
    if (focusAfterSelect.current) {
      focusAfterSelect.current = false;
      row.focus({ preventScroll: true });
    }
  }, [selectedId]);

  const onRowKey = (event: KeyboardEvent<HTMLTableRowElement>, index: number) => {
    let target: ResupplyRequest | undefined;
    if (event.key === "ArrowDown") target = visible[Math.min(visible.length - 1, index + 1)];
    else if (event.key === "ArrowUp") target = visible[Math.max(0, index - 1)];
    else if (event.key === "Home") target = visible[0];
    else if (event.key === "End") target = visible[visible.length - 1];
    else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const current = visible[index];
      if (current) onSelect(current.id, true);
      return;
    } else return;
    event.preventDefault();
    if (target && target.id !== selectedId) {
      focusAfterSelect.current = true;
      onSelect(target.id, false);
    }
  };

  const filters = [
    { value: "all", label: "All", count: requests.length },
    {
      value: "attention",
      label: "Needs attention",
      count: requests.filter((request) => attentionFor(request, flights) !== null).length,
    },
    { value: "held", label: "Held", count: requests.filter((request) => request.held).length },
    ...REQUEST_STATUSES.map((status) => ({
      value: status as string,
      label: STATUS_LABEL[status],
      count: requests.filter((request) => request.status === status).length,
    })),
  ];

  return (
    <section
      id="queue"
      aria-label="Request queue"
      className="flex min-h-0 min-w-0 scroll-mt-14 flex-col bg-card lg:scroll-mt-0"
    >
      <PanelHeader title="Queue">
        <span className="shrink-0 text-[11px] text-muted-foreground">
          {visible.length} / {requests.length}
        </span>
      </PanelHeader>
      <div className="grid shrink-0 grid-cols-1 gap-2 border-b border-border p-3 min-[360px]:grid-cols-[minmax(0,1fr)_auto]">
        <input
          type="search"
          aria-label="Search by request ID or sender"
          placeholder="Search requests"
          value={query}
          onChange={(event) => onQuery(event.target.value)}
          className="h-11 min-w-0 rounded-sm border border-input bg-card px-2 text-[13px] placeholder:text-muted-foreground sm:h-9"
        />
        <select
          aria-label="Filter requests"
          value={statusFilter}
          onChange={(event) => onStatusFilter(event.target.value)}
          className="h-11 max-w-full rounded-sm border border-input bg-card px-2 text-[13px] sm:h-9"
        >
          {filters.map((filter) => (
            <option key={filter.value} value={filter.value}>
              {filter.label} ({filter.count})
            </option>
          ))}
        </select>
      </div>
      <div ref={bodyRef} className="relative max-h-[70dvh] min-h-0 flex-1 overflow-auto">
        <table role="grid" aria-label="Requests" className="w-full border-collapse text-left">
          <thead className="sticky top-0 z-10 bg-card">
            <tr className="h-[28px] text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase [&>th]:border-b [&>th]:border-border [&>th]:px-2 [&>th]:font-semibold">
              <th scope="col" className="w-14">
                ID
              </th>
              <th scope="col">Sender</th>
              <th scope="col" className="hidden w-full sm:table-cell">
                Outstanding
              </th>
              <th scope="col" className="text-right">
                Age
              </th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((request, index) => {
              const attention = attentionFor(request, flights);
              const selected = request.id === selectedId;
              const outstanding = outstandingText(request, flights);
              return (
                <tr
                  key={request.id}
                  data-request-id={request.id}
                  aria-selected={selected}
                  tabIndex={request.id === tabStopId ? 0 : -1}
                  onClick={() => onSelect(request.id, true)}
                  onKeyDown={(event) => onRowKey(event, index)}
                  className={cn(
                    "h-[34px] cursor-pointer border-b border-border/70 focus-visible:-outline-offset-2 [&>td]:px-2",
                    selected
                      ? "bg-accent shadow-[inset_3px_0_0_var(--color-primary)]"
                      : "hover:bg-accent/60",
                  )}
                >
                  <td className="whitespace-nowrap">
                    <span className="text-[14px] font-semibold underline decoration-foreground/40 underline-offset-2">
                      {request.id}
                    </span>
                  </td>
                  <td className="max-w-0 py-1 whitespace-nowrap sm:max-w-none">
                    {request.sender}
                    <span className="block truncate text-[11px] text-muted-foreground sm:hidden">
                      {outstanding}
                    </span>
                  </td>
                  <td
                    className="hidden max-w-0 truncate text-muted-foreground sm:table-cell"
                    title={outstanding}
                  >
                    <span className={outstanding === "None" ? undefined : "text-foreground"}>
                      {outstanding}
                    </span>
                  </td>
                  <td className="text-right whitespace-nowrap text-muted-foreground">
                    {formatAge(minutesBetween(request.receivedAt, snapshot.takenAt))}
                  </td>
                  <td className="py-1 sm:whitespace-nowrap">
                    <span
                      className={cn(
                        "flex items-center gap-1.5 leading-tight",
                        statusTextClass(request.status, attention),
                      )}
                    >
                      <StatusGlyph status={request.status} attention={attention} />
                      {statusText(request, attention)}
                      {request.held && <HeldBadge reason={request.heldReason} />}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {visible.length === 0 && (
          <p className="p-4 text-center text-muted-foreground">No matching requests.</p>
        )}
      </div>
    </section>
  );
}

import { useEffect, useRef, type KeyboardEvent } from "react";

import { PanelHeader, StatusGlyph, statusTextClass } from "./bits";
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
      (statusFilter === "all" || request.status === statusFilter) &&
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
    if (!body || !row) return;
    const top = row.offsetTop;
    if (top < body.scrollTop + 30) body.scrollTop = Math.max(0, top - 30);
    else if (top + row.offsetHeight > body.scrollTop + body.clientHeight)
      body.scrollTop = top + row.offsetHeight - body.clientHeight;
    if (focusAfterSelect.current) {
      focusAfterSelect.current = false;
      row.focus();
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
      className="flex min-h-0 min-w-0 scroll-mt-10 flex-col bg-card"
    >
      <PanelHeader title="Request queue">
        <span className="shrink-0 text-[11px] text-muted-foreground">
          {visible.length} of {requests.length} requests
        </span>
      </PanelHeader>
      <div className="flex shrink-0 flex-col gap-2 border-b border-border p-2">
        <input
          type="search"
          aria-label="Search by request ID or sender"
          placeholder="Search by ID or sender"
          value={query}
          onChange={(event) => onQuery(event.target.value)}
          className="h-7 w-full rounded-[3px] border border-input bg-background px-2 text-[13px] placeholder:text-muted-foreground"
        />
        <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-1">
          {filters.map((filter) => (
            <button
              key={filter.value}
              type="button"
              aria-pressed={statusFilter === filter.value}
              onClick={() => onStatusFilter(filter.value)}
              className={cn(
                "flex h-6 items-center gap-1 rounded-[3px] border px-2 text-[12px] whitespace-nowrap",
                statusFilter === filter.value
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-border text-muted-foreground hover:bg-accent hover:text-foreground",
              )}
            >
              {filter.label}
              <span className="opacity-70">{filter.count}</span>
            </button>
          ))}
        </div>
      </div>
      <div ref={bodyRef} className="relative min-h-0 flex-1 overflow-auto">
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
                      ? "bg-primary/15 shadow-[inset_2px_0_0_var(--color-primary)]"
                      : "hover:bg-accent/60",
                  )}
                >
                  <td className="font-medium whitespace-nowrap">{request.id}</td>
                  <td className="py-1 whitespace-nowrap">
                    {request.sender}
                    <span className="block max-w-[36vw] truncate text-[11px] text-muted-foreground sm:hidden">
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
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {visible.length === 0 && (
          <p className="p-4 text-center text-muted-foreground">
            No requests match this search and filter.
          </p>
        )}
      </div>
    </section>
  );
}

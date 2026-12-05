import { Fragment, useState, type KeyboardEvent } from "react";

import { FLIGHT_STATUS_COLOR, SectionTitle, Tag } from "./bits";
import { cn } from "@/lib/utils";
import {
  FLIGHT_STATUS_LABEL,
  STATUS_LABEL,
  formatAge,
  formatTime,
  formatTimeSec,
  itemBreakdown,
  minutesBetween,
  summarize,
  summarizeQuantities,
} from "@/monitor/derive";
import type { AuditKind, Flight, ResupplyRequest, Snapshot } from "@/monitor/types";

export type RecordsTab = "flights" | "audit";

const KIND_LABEL: Record<AuditKind, string> = {
  message: "Message",
  request: "Request",
  clarification: "Clarification",
  decision: "Operator decision",
  flight: "Flight",
  report: "Report",
  status: "Status",
};

function FlightReport({
  snapshot,
  request,
  flight,
}: {
  snapshot: Snapshot;
  request: ResupplyRequest;
  flight: Flight;
}) {
  const breakdown = itemBreakdown(request, snapshot.flights);
  const needed = summarize(breakdown, "needed");
  const inFlight = summarize(breakdown, "inFlight");
  return (
    <div className="grid gap-4 border-b border-border bg-background px-3 py-3 md:grid-cols-2">
      <div>
        <SectionTitle>{flight.id} report</SectionTitle>
        {flight.reportText ? (
          <>
            <blockquote className="rounded-[3px] border border-border bg-card px-2.5 py-2 leading-relaxed">
              {flight.reportText}
            </blockquote>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Flight simulator · reported {formatTimeSec(flight.reportedAt)}
            </p>
          </>
        ) : flight.status === "overdue" ? (
          <p className="text-destructive">
            No report received. It was due at {formatTime(flight.reportDueAt)} and is{" "}
            {formatAge(minutesBetween(flight.reportDueAt, snapshot.takenAt))} overdue at this
            snapshot. The outcome is unresolved.
          </p>
        ) : (
          <p className="text-muted-foreground">
            No report yet. It is due at {formatTime(flight.reportDueAt)}.
          </p>
        )}
        {flight.cause && (
          <p className="mt-2">
            <span className="text-muted-foreground">Reported cause: </span>
            {flight.cause}
          </p>
        )}
      </div>
      <div>
        <SectionTitle>Quantities</SectionTitle>
        <table aria-label={`${flight.id} quantities`} className="w-full border-collapse text-left">
          <thead>
            <tr className="h-6 text-[11px] text-muted-foreground [&>th]:border-b [&>th]:border-border [&>th]:font-medium">
              <th scope="col">Item</th>
              <th scope="col" className="text-right">
                Requested
              </th>
              <th scope="col" className="text-right">
                Loaded
              </th>
              <th scope="col" className="text-right">
                Reported dropped
              </th>
            </tr>
          </thead>
          <tbody>
            {request.items.map((item) => (
              <tr key={item.key} className="h-[28px] border-b border-border/60">
                <th scope="row" className="font-normal capitalize">
                  {item.name}
                  {item.unit ? ` (${item.unit})` : ""}
                </th>
                <td className="text-right">{item.requested}</td>
                <td className="text-right">{flight.loaded[item.key] ?? 0}</td>
                <td className="text-right font-semibold">
                  {flight.reported ? (flight.reported[item.key] ?? 0) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2">
          <span className="text-muted-foreground">Effect on {request.id}: </span>
          <span className="font-semibold">{STATUS_LABEL[request.status]}</span> — still needed:{" "}
          {needed || "0"} · in flight: {inFlight || "0"}
        </p>
      </div>
    </div>
  );
}

export function RecordsTabs({
  snapshot,
  request,
  tab,
  openFlightId,
  onTab,
  onToggleFlight,
}: {
  snapshot: Snapshot;
  request: ResupplyRequest;
  tab: RecordsTab;
  openFlightId: string;
  onTab: (tab: RecordsTab) => void;
  onToggleFlight: (flightId: string) => void;
}) {
  const flights = snapshot.flights.filter((flight) => flight.requestId === request.id);
  const events = snapshot.audit.filter((event) => event.requestId === request.id);
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());

  const toggleEvent = (id: string) =>
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const next: RecordsTab = tab === "flights" ? "audit" : "flights";
    onTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  };

  const tabs: { value: RecordsTab; label: string; count: number }[] = [
    { value: "flights", label: "Flights", count: flights.length },
    { value: "audit", label: "Audit", count: events.length },
  ];

  return (
    <section
      id="records"
      aria-label="Flights and audit"
      className="scroll-mt-10 border-t border-border bg-card"
    >
      <div className="flex flex-wrap items-center gap-x-3 border-b border-border px-3">
        <div role="tablist" aria-label="Records for the selected request" className="flex">
          {tabs.map((item) => (
            <button
              key={item.value}
              id={`tab-${item.value}`}
              type="button"
              role="tab"
              aria-selected={tab === item.value}
              aria-controls={`panel-${item.value}`}
              tabIndex={tab === item.value ? 0 : -1}
              onClick={() => onTab(item.value)}
              onKeyDown={onTabKey}
              className={cn(
                "-mb-px flex h-[34px] items-center gap-1.5 border-b-2 px-3 text-[13px] focus-visible:-outline-offset-2",
                tab === item.value
                  ? "border-primary font-semibold text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {item.label}
              <span className="text-[11px] opacity-70">{item.count}</span>
            </button>
          ))}
        </div>
        <p className="py-1 text-[12px] text-muted-foreground">
          For{" "}
          <span className="font-medium text-foreground">
            {request.id} / {request.sender}
          </span>
        </p>
        <Tag className="ml-auto">Operator actions in JetBrains</Tag>
      </div>

      {tab === "flights" ? (
        <div id="panel-flights" role="tabpanel" aria-labelledby="tab-flights">
          {flights.length === 0 ? (
            <p className="px-3 py-4 text-muted-foreground">
              No flights linked to {request.id}. A flight appears here once the operator approves
              one in JetBrains.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table
                aria-label={`Flights for ${request.id}`}
                className="w-full min-w-[860px] border-collapse text-left"
              >
                <thead>
                  <tr className="h-[28px] text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase [&>th]:border-b [&>th]:border-border [&>th]:px-3 [&>th]:font-semibold">
                    <th scope="col">Flight</th>
                    <th scope="col">Request</th>
                    <th scope="col">Status</th>
                    <th scope="col">Approved</th>
                    <th scope="col">Launched</th>
                    <th scope="col">Report due</th>
                    <th scope="col">Reported</th>
                    <th scope="col">Reported quantities</th>
                    <th scope="col">Reported cause</th>
                    <th scope="col">
                      <span className="sr-only">Report</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {flights.map((flight) => {
                    const open = flight.id === openFlightId;
                    return (
                      <Fragment key={flight.id}>
                        <tr
                          className={cn(
                            "h-[34px] border-b border-border/70 [&>td]:px-3",
                            open && "bg-primary/10",
                          )}
                        >
                          <td className="font-semibold">{flight.id}</td>
                          <td>{flight.requestId}</td>
                          <td
                            className={cn(
                              "font-medium whitespace-nowrap",
                              FLIGHT_STATUS_COLOR[flight.status],
                            )}
                          >
                            {FLIGHT_STATUS_LABEL[flight.status]}
                          </td>
                          <td>{formatTime(flight.approvedAt)}</td>
                          <td>{formatTime(flight.launchedAt)}</td>
                          <td>{formatTime(flight.reportDueAt)}</td>
                          <td>{flight.reportedAt ? formatTime(flight.reportedAt) : "None yet"}</td>
                          <td>
                            {flight.reported ? (
                              `${summarizeQuantities(request.items, flight.reported)} dropped`
                            ) : (
                              <span className="text-muted-foreground">Awaiting report</span>
                            )}
                          </td>
                          <td>
                            {flight.cause ?? <span className="text-muted-foreground">—</span>}
                          </td>
                          <td className="text-right">
                            <button
                              type="button"
                              aria-expanded={open}
                              aria-label={`${open ? "Close" : "Open"} ${flight.id} report`}
                              onClick={() => onToggleFlight(flight.id)}
                              className="h-6 rounded-[3px] border border-border px-2 text-[12px] whitespace-nowrap text-primary hover:bg-accent"
                            >
                              {open ? "Close report" : "Open report"}
                            </button>
                          </td>
                        </tr>
                        {open && (
                          <tr>
                            <td colSpan={10} className="p-0">
                              <FlightReport snapshot={snapshot} request={request} flight={flight} />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div id="panel-audit" role="tabpanel" aria-labelledby="tab-audit">
          <ol aria-label={`Audit history for ${request.id}`}>
            {events.map((event) => {
              const open = expanded.has(event.id);
              return (
                <li key={event.id} className="border-b border-border/70">
                  <div className="grid min-h-[34px] grid-cols-[4.5rem_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 px-3 py-1 md:grid-cols-[4.5rem_8.5rem_11rem_minmax(0,1fr)_auto]">
                    <time dateTime={event.at} className="text-muted-foreground">
                      {formatTimeSec(event.at)}
                    </time>
                    <span className="font-medium">{KIND_LABEL[event.kind]}</span>
                    <span className="col-start-2 text-[12px] text-muted-foreground md:col-start-auto">
                      {event.source}
                    </span>
                    <span className="col-span-2 col-start-2 md:col-span-1 md:col-start-auto">
                      {event.summary}
                    </span>
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-label={`${open ? "Hide" : "Show"} details for ${formatTimeSec(event.at)} ${KIND_LABEL[event.kind]}`}
                      onClick={() => toggleEvent(event.id)}
                      className="col-start-3 row-start-1 h-6 rounded-[3px] border border-border px-2 text-[12px] text-primary hover:bg-accent md:col-start-auto md:row-start-auto"
                    >
                      {open ? "Hide" : "Details"}
                    </button>
                  </div>
                  {open && (
                    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-0.5 bg-background px-3 py-2 text-[12px] md:pl-[5.25rem]">
                      <dt className="text-muted-foreground">Event ID</dt>
                      <dd>{event.id}</dd>
                      <dt className="text-muted-foreground">Previous hash</dt>
                      <dd className="font-mono break-all">{event.prevHash}</dd>
                      <dt className="text-muted-foreground">Event hash</dt>
                      <dd className="font-mono break-all">{event.hash}</dd>
                      <dt className="text-muted-foreground">Source</dt>
                      <dd>{event.source}</dd>
                    </dl>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </section>
  );
}

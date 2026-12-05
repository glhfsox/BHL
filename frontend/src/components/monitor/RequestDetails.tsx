import type { ReactNode } from "react";

import {
  FLIGHT_STATUS_COLOR,
  PanelHeader,
  SectionTitle,
  StatusGlyph,
  Tag,
  statusTextClass,
} from "./bits";
import { cn } from "@/lib/utils";
import {
  FLIGHT_STATUS_LABEL,
  attentionFor,
  formatAge,
  formatQty,
  formatTimeSec,
  itemBreakdown,
  minutesBetween,
  statusText,
  summarize,
  summarizeQuantities,
} from "@/monitor/derive";
import type { Flight, ResupplyRequest, Snapshot } from "@/monitor/types";

function highlightQuotes(text: string, quotes: string[]): ReactNode[] {
  const spans = quotes
    .map((quote) => ({ start: text.indexOf(quote), length: quote.length }))
    .filter((span) => span.start >= 0)
    .sort((a, b) => a.start - b.start);
  const parts: ReactNode[] = [];
  let cursor = 0;
  for (const span of spans) {
    if (span.start < cursor) continue;
    if (span.start > cursor) parts.push(text.slice(cursor, span.start));
    parts.push(
      <mark
        key={span.start}
        className="rounded-[2px] bg-accent px-0.5 text-foreground underline decoration-muted-foreground decoration-dotted underline-offset-2"
      >
        {text.slice(span.start, span.start + span.length)}
      </mark>,
    );
    cursor = span.start + span.length;
  }
  if (cursor < text.length) parts.push(text.slice(cursor));
  return parts;
}

function flightSummary(request: ResupplyRequest, flight: Flight): string {
  if (flight.status === "delivered" && flight.reported)
    return `reported ${summarizeQuantities(request.items, flight.reported)} dropped`;
  if (flight.status === "lost") return "no drop confirmed";
  return `carrying ${summarizeQuantities(request.items, flight.loaded)}`;
}

export function RequestDetails({
  snapshot,
  request,
  onOpenFlight,
}: {
  snapshot: Snapshot;
  request: ResupplyRequest;
  onOpenFlight: (flightId: string) => void;
}) {
  const flights = snapshot.flights.filter((flight) => flight.requestId === request.id);
  const attention = attentionFor(request, snapshot.flights);
  const breakdown = itemBreakdown(request, snapshot.flights);
  const needed = summarize(breakdown, "needed");
  const inFlight = summarize(breakdown, "inFlight");
  const quotes = request.evidence.flatMap((field) => (field.quote ? [field.quote] : []));

  return (
    <section
      id="details"
      aria-label="Request details"
      className="flex min-h-0 min-w-0 scroll-mt-10 flex-col bg-card lg:col-span-2 xl:col-span-1"
    >
      <PanelHeader title="Request details">
        <Tag>Operator actions in JetBrains</Tag>
      </PanelHeader>
      <div className="min-h-0 flex-1 overflow-auto">
        <div className="border-b border-border px-3 py-2.5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h3 className="text-[15px] font-semibold">
              {request.id} <span className="text-muted-foreground">/</span> {request.sender}
            </h3>
            <span
              className={cn(
                "flex items-center gap-1.5 font-medium",
                statusTextClass(request.status, attention),
              )}
            >
              <StatusGlyph status={request.status} attention={attention} />
              {statusText(request, attention, true)}
            </span>
          </div>
          <p className="mt-1 flex flex-wrap gap-x-3 text-[12px] text-muted-foreground">
            <span>Received {formatTimeSec(request.receivedAt)}</span>
            <span>Age {formatAge(minutesBetween(request.receivedAt, snapshot.takenAt))}</span>
            {request.location ? (
              <span>{request.location.label}</span>
            ) : (
              <span className="text-warning">Location unconfirmed</span>
            )}
          </p>
        </div>

        <div className="border-b border-border px-3 py-2.5">
          <SectionTitle>Why it is in this state</SectionTitle>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
            <dt className="text-muted-foreground">Still needed</dt>
            <dd className="font-semibold">{needed || "0"}</dd>
            <dt className="text-muted-foreground">In flight</dt>
            <dd className="font-semibold">{inFlight || "0"}</dd>
          </dl>
          <p className="mt-1.5 text-[12px] text-muted-foreground">{request.stateNote}</p>
          {flights.length > 0 && (
            <ul className="mt-2 flex flex-col gap-1">
              {flights.map((flight) => (
                <li key={flight.id}>
                  <button
                    type="button"
                    onClick={() => onOpenFlight(flight.id)}
                    className="flex min-h-[26px] w-full flex-wrap items-center gap-x-2 rounded-[3px] border border-border px-2 py-0.5 text-left text-[12px] hover:bg-accent"
                  >
                    <span className="font-semibold">{flight.id}</span>
                    <span className={FLIGHT_STATUS_COLOR[flight.status]}>
                      {FLIGHT_STATUS_LABEL[flight.status]}
                    </span>
                    <span className="text-muted-foreground">{flightSummary(request, flight)}</span>
                    <span className="ml-auto text-primary">View report</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {request.clarification && (
          <div className="border-b border-border px-3 py-2.5 shadow-[inset_2px_0_0_var(--color-warning)]">
            <SectionTitle>Awaiting clarification</SectionTitle>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1">
              <dt className="text-muted-foreground">Missing field</dt>
              <dd className="font-semibold text-warning">{request.clarification.missingField}</dd>
              <dt className="text-muted-foreground">Draft question</dt>
              <dd>“{request.clarification.draftQuestion}”</dd>
            </dl>
            <p className="mt-1.5 text-[12px] text-muted-foreground">
              Drafted {formatTimeSec(request.clarification.draftedAt)}. Not sent — the operator
              sends or edits it in JetBrains.
            </p>
          </div>
        )}

        <div className="border-b border-border px-3 py-2.5">
          <SectionTitle>Original radio message</SectionTitle>
          <blockquote className="rounded-[3px] border border-border bg-background px-2.5 py-2 leading-relaxed">
            {highlightQuotes(request.message.text, quotes)}
          </blockquote>
          <p className="mt-1 text-[11px] text-muted-foreground">
            {request.message.id} · {request.message.channel} · received{" "}
            {formatTimeSec(request.message.receivedAt)}
          </p>
        </div>

        <div className="border-b border-border px-3 py-2.5">
          <SectionTitle>Extracted fields and supporting quotes</SectionTitle>
          <table aria-label="Extracted fields" className="w-full border-collapse text-left">
            <thead>
              <tr className="h-6 text-[11px] text-muted-foreground [&>th]:border-b [&>th]:border-border [&>th]:pr-2 [&>th]:font-medium">
                <th scope="col">Field</th>
                <th scope="col">Value</th>
                <th scope="col">Quote from message</th>
              </tr>
            </thead>
            <tbody>
              {request.evidence.map((field) => (
                <tr key={field.field} className="h-[28px] border-b border-border/60 [&>td]:pr-2">
                  <td className="text-muted-foreground">{field.field}</td>
                  <td className={cn("font-medium", field.quote === null && "text-warning")}>
                    {field.value}
                  </td>
                  <td>
                    {field.quote === null ? (
                      <span className="text-warning">No quote — not in message</span>
                    ) : (
                      <q>{field.quote}</q>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="px-3 py-2.5">
          <SectionTitle>Supplies</SectionTitle>
          <table aria-label="Supplies breakdown" className="w-full border-collapse text-left">
            <thead>
              <tr className="h-6 text-[11px] text-muted-foreground [&>th]:border-b [&>th]:border-border [&>th]:font-medium">
                <th scope="col">Item</th>
                <th scope="col" className="text-right">
                  Requested
                </th>
                <th scope="col" className="text-right">
                  Delivered
                </th>
                <th scope="col" className="text-right">
                  In flight
                </th>
                <th scope="col" className="text-right">
                  Still needed
                </th>
              </tr>
            </thead>
            <tbody>
              {breakdown.map((line) => (
                <tr key={line.item.key} className="h-[28px] border-b border-border/60">
                  <th scope="row" className="font-normal capitalize">
                    {line.item.name}
                    {line.item.unit ? ` (${line.item.unit})` : ""}
                  </th>
                  <td className="text-right">{line.requested}</td>
                  <td className="text-right">{line.delivered}</td>
                  <td className="text-right">{line.inFlight}</td>
                  <td
                    className={cn(
                      "text-right",
                      line.needed > 0 ? "font-semibold" : "text-muted-foreground",
                    )}
                  >
                    <span className="sr-only">{formatQty(line.item, line.needed)}: </span>
                    {line.needed}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1.5 text-[11px] text-muted-foreground">
            Delivered counts only what a flight report says was dropped.
          </p>
        </div>
      </div>
    </section>
  );
}

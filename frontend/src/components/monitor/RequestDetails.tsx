import { useState, type ReactNode } from "react";

import {
  FLIGHT_STATUS_COLOR,
  HeldBadge,
  PanelHeader,
  linkClass,
  SectionTitle,
  StatusGlyph,
  statusTextClass,
} from "./bits";
import { ProposalPanel } from "./ProposalCard";
import { RequestEditForm } from "./RequestEditForm";
import { cn } from "@/lib/utils";
import {
  FLIGHT_STATUS_LABEL,
  attentionFor,
  formatQty,
  formatTimeSec,
  itemBreakdown,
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
  if (flight.status === "returned")
    return `brought back ${summarizeQuantities(request.items, flight.loaded)}`;
  if (flight.status === "approved")
    return `loading ${summarizeQuantities(request.items, flight.loaded)}, not launched`;
  return `carrying ${summarizeQuantities(request.items, flight.loaded)}`;
}

export function RequestDetails({
  snapshot,
  request,
  onOpenFlight,
  refresh,
  stale,
}: {
  snapshot: Snapshot;
  request: ResupplyRequest;
  onOpenFlight: (flightId: string) => void;
  refresh: () => Promise<unknown>;
  stale: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const proposals = snapshot.proposals.filter((p) => p.requestId === request.id);
  const itemName = (sku: string) => request.items.find((i) => i.key === sku)?.name ?? sku;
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
      className="flex min-h-0 min-w-0 scroll-mt-14 flex-col bg-card lg:scroll-mt-0"
    >
      <PanelHeader title="Details" />
      <div className="min-h-0 flex-1 overflow-auto">
        {/* Fixed height and one line per row, so the sections below stay put between requests. */}
        <div className="flex h-24 shrink-0 flex-col justify-center border-b border-border px-4 py-4">
          <h3
            title={`${request.id} / ${request.sender}`}
            className="font-display truncate text-[17px] font-bold"
          >
            {request.id} <span className="text-muted-foreground">/</span> {request.sender}
          </h3>
          <span
            className={cn(
              "mt-1 flex min-w-0 items-center gap-1.5 truncate font-medium",
              statusTextClass(request.status, attention),
            )}
          >
            <StatusGlyph status={request.status} attention={attention} />
            <span className="truncate">{statusText(request, attention, true)}</span>
            {request.held && <HeldBadge reason={request.heldReason} />}
          </span>
          <p className="mt-1 flex gap-x-3 truncate text-[12px] text-muted-foreground">
            <span>Received {formatTimeSec(request.receivedAt)}</span>
            {request.location ? (
              <span>{request.location.label}</span>
            ) : (
              <span className="text-warning">Location unconfirmed</span>
            )}
          </p>
        </div>

        {editing ? (
          <RequestEditForm
            key={`edit-${request.id}`}
            snapshot={snapshot}
            request={request}
            refresh={refresh}
            stale={stale}
            onClose={() => setEditing(false)}
          />
        ) : (
          request.status !== "closed" && (
            <div className="border-b border-border px-3 py-2">
              <button
                type="button"
                className="rounded border border-border px-3 py-1 font-semibold hover:bg-accent"
                onClick={() => setEditing(true)}
              >
                Edit
              </button>
            </div>
          )
        )}

        <ProposalPanel
          key={request.id}
          proposals={proposals}
          itemName={itemName}
          refresh={refresh}
          stale={stale}
        />

        <div className="border-b border-border px-3 py-2.5">
          <SectionTitle>Delivery status</SectionTitle>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
            <dt className="text-muted-foreground">Still needed</dt>
            <dd className="font-semibold">{needed || "0"}</dd>
            <dt className="text-muted-foreground">In flight</dt>
            <dd className="font-semibold">{inFlight || "0"}</dd>
          </dl>
          {/* Reserve two lines for the note and give rows a fixed height, so "View report" stays put. */}
          <p className="mt-1.5 line-clamp-2 min-h-8 text-[12px] text-muted-foreground">
            {request.stateNote}
          </p>
          {flights.length > 0 && (
            <ul className="mt-2 flex flex-col gap-1.5">
              {flights.map((flight) => (
                <li key={flight.id}>
                  <button
                    type="button"
                    onClick={() => onOpenFlight(flight.id)}
                    className="group/flight flex h-10 w-full items-center gap-x-2 rounded-[3px] border border-border px-3 text-left text-[12px] hover:bg-accent"
                  >
                    <span className="shrink-0 text-[14px] font-semibold underline decoration-foreground/40 underline-offset-2 group-hover/flight:decoration-foreground">
                      {flight.id}
                    </span>
                    <span className={cn("shrink-0", FLIGHT_STATUS_COLOR[flight.status])}>
                      {FLIGHT_STATUS_LABEL[flight.status]}
                    </span>
                    <span className="min-w-0 truncate text-muted-foreground">
                      {flightSummary(request, flight)}
                    </span>
                    <span className="ml-auto shrink-0 font-semibold whitespace-nowrap text-foreground underline decoration-foreground/40 underline-offset-2 group-hover/flight:decoration-foreground">
                      View report
                    </span>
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
              Unsent · Drafted {formatTimeSec(request.clarification.draftedAt)}
            </p>
          </div>
        )}

        {request.unclearItems.length > 0 && (
          <div className="border-b border-border px-3 py-2.5 shadow-[inset_2px_0_0_var(--color-warning)]">
            <SectionTitle>Items without a quantity</SectionTitle>
            <ul aria-label="Unclear items" className="flex flex-col gap-1.5">
              {request.unclearItems.map((unclear) => (
                <li key={unclear.key} className="border-b border-border/60 pb-1.5 last:border-b-0">
                  <span className="font-semibold capitalize">{unclear.name}</span>
                  <span className="text-muted-foreground"> � </span>
                  <q>{unclear.quote}</q>
                  <p className="text-[12px] text-warning">{unclear.question}</p>
                </li>
              ))}
            </ul>
          </div>
        )}

        <details className="border-b border-border px-3 py-2.5">
          <summary className="w-fit cursor-pointer font-semibold">
            Radio messages ({request.messages.length})
          </summary>
          <ol aria-label="Radio messages" className="mt-2 flex flex-col gap-2">
            {request.messages.map((message, index) => (
              <li key={message.id}>
                <p className="text-[11px] text-muted-foreground">
                  {index === 0 ? "Original" : "Follow-up"} � {message.id} � {message.channel} �{" "}
                  {formatTimeSec(message.receivedAt)}
                </p>
                <blockquote className="mt-0.5 rounded-[3px] border border-border bg-background px-2.5 py-2 leading-relaxed">
                  {index === 0 ? highlightQuotes(message.text, quotes) : message.text}
                </blockquote>
              </li>
            ))}
          </ol>
        </details>

        <details className="border-b border-border px-3 py-2.5">
          <summary className="w-fit cursor-pointer font-semibold">Extracted fields</summary>
          <table aria-label="Extracted fields" className="mt-2 w-full border-collapse text-left">
            <thead>
              <tr className="h-6 text-[11px] text-muted-foreground [&>th]:border-b [&>th]:border-border [&>th]:pr-2 [&>th]:font-medium">
                <th scope="col">Field</th>
                <th scope="col">Value</th>
                <th scope="col">Quote</th>
              </tr>
            </thead>
            <tbody>
              {request.evidence.map((field) => (
                <tr key={field.field} className="h-[28px] border-b border-border/60 [&>td]:pr-2">
                  <td className="text-muted-foreground">{field.field}</td>
                  <td
                    className={cn(
                      "font-medium",
                      field.quote === null && !field.source && "text-warning",
                    )}
                  >
                    {field.value}
                  </td>
                  <td>
                    {field.source === "operator" ? (
                      <span className="text-muted-foreground">Entered by operator</span>
                    ) : field.quote === null ? (
                      <span className="text-warning">No quote</span>
                    ) : (
                      <q>{field.quote}</q>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>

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
                    {line.confirmedNeed !== line.needed && (
                      <span
                        className="block text-[11px] font-normal text-muted-foreground"
                        title="Still needed if everything in flight is lost"
                      >
                        {line.confirmedNeed} if lost
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

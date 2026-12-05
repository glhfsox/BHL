import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { IntakeBacklog } from "@/components/monitor/FailedInbox";
import { RequestDetails } from "@/components/monitor/RequestDetails";
import { RequestQueue } from "@/components/monitor/RequestQueue";
import { fixtureSnapshot } from "@/monitor/fixture";
import type { ResupplyRequest, Snapshot } from "@/monitor/types";

const base = fixtureSnapshot.requests[0] as ResupplyRequest;

function queue(statusFilter: string, snapshot: Snapshot = fixtureSnapshot) {
  return render(
    <RequestQueue
      snapshot={snapshot}
      selectedId={snapshot.requests[0]?.id ?? ""}
      query=""
      statusFilter={statusFilter}
      onQuery={() => {}}
      onStatusFilter={() => {}}
      onSelect={() => {}}
    />,
  );
}

it("shows a held badge with its reason and filters held requests", () => {
  const held = fixtureSnapshot.requests.filter((request) => request.held);
  expect(held.length).toBeGreaterThan(0);
  const { unmount } = queue("all");
  expect(screen.getAllByTitle(held[0]?.heldReason ?? "")[0]).toHaveTextContent("Held");
  unmount();
  queue("held");
  const rows = within(screen.getByRole("grid", { name: "Requests" })).getAllByRole("row");
  expect(rows).toHaveLength(held.length + 1);
  expect(screen.getByRole("option", { name: `Held (${held.length})` })).toBeTruthy();
});

it("shows every message and every unclear item of a request", () => {
  const request: ResupplyRequest = {
    ...base,
    messages: [
      { id: "M-1", receivedAt: "2026-12-05T10:00:00Z", channel: "radio", text: "First words" },
      { id: "M-2", receivedAt: "2026-12-05T10:05:00Z", channel: "radio", text: "Second words" },
    ],
    unclearItems: [
      {
        key: "a",
        name: "water",
        singular: "water",
        quote: "some water",
        question: "How much water?",
      },
      {
        key: "b",
        name: "blankets",
        singular: "blanket",
        quote: "a few blankets",
        question: "How many blankets?",
      },
    ],
  };
  render(<RequestDetails snapshot={fixtureSnapshot} request={request} onOpenFlight={() => {}} />);
  const messages = within(screen.getByRole("list", { name: "Radio messages", hidden: true }));
  expect(messages.getAllByRole("listitem", { hidden: true })).toHaveLength(2);
  expect(screen.getByText("Second words")).toBeTruthy();
  const unclear = within(screen.getByRole("list", { name: "Unclear items" }));
  expect(unclear.getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getByText("How much water?")).toBeTruthy();
  expect(screen.getByText("How many blankets?")).toBeTruthy();
});

it("shows pending and failed backlog counts and the pending rows", () => {
  render(<IntakeBacklog inbox={{ ...fixtureSnapshot.inbox, pendingCount: 7, failedCount: 3 }} />);
  expect(screen.getByTestId("pending-count")).toHaveTextContent("7");
  expect(screen.getByTestId("failed-count")).toHaveTextContent("3");
  fireEvent.click(screen.getByText("Show pending messages"));
  expect(screen.getAllByRole("listitem", { hidden: true }).length).toBe(
    fixtureSnapshot.inbox.pending.length,
  );
});

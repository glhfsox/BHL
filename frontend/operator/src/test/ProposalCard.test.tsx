// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProposalCard } from "../components/ProposalCard";
import type { OpenProposal } from "../lib/api";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const proposal: OpenProposal = {
  id: 42, requestId: "R-12", at: "2026-12-06T10:00:00Z", roundId: "r1", attempt: 1,
  droneId: "D-1", spoolTypeId: "S-5", items: { water: 4, med: 2 }, scoreTotal: 1,
  distanceKm: 3.2, cargoKg: 6, card: "card text",
  checks: [{ check: "weight", ok: true, detail: "6 <= 10" }, { check: "battery", ok: false, detail: "low" }],
  split: false,
};
const catalog = [{ sku: "water", name: "Water", unit: "l" }, { sku: "med", name: "Medkit", unit: "pc" }, { sku: "food", name: "Food", unit: "kg" }];
const drones = [{ id: "D-1", status: "ready" }, { id: "D-2", status: "ready" }];
const spoolTypes = [{ id: "S-5", lengthKm: 5 }, { id: "S-10", lengthKm: 10 }];

function setup(reply: unknown, onDone = vi.fn()) {
  const f = vi.fn(async () => ({ json: async () => reply }));
  vi.stubGlobal("fetch", f);
  render(<ProposalCard proposal={proposal} catalog={catalog} drones={drones} spoolTypes={spoolTypes} stale={false} onDone={onDone} />);
  return { f, onDone };
}
const body = (f: ReturnType<typeof vi.fn>) => JSON.parse((f.mock.calls[0] as unknown as [string, { body: string }])[1].body);

describe("ProposalCard", () => {
  it("approve posts the proposal id", async () => {
    const { f, onDone } = setup({ ok: true, flight_id: "F-7" });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(body(f)).toEqual({ proposal_id: 42, decision: "approve" });
    expect(screen.getByText("Approved: flight F-7")).toBeTruthy();
  });

  it("reject with other requires text", async () => {
    const { f } = setup({ ok: true });
    fireEvent.click(screen.getByRole("button", { name: "Reject…" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "other" } });
    const confirm = screen.getByRole("button", { name: "Confirm reject" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason text"), { target: { value: "road closed" } });
    expect(confirm.disabled).toBe(false);
    fireEvent.click(confirm);
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(body(f)).toEqual({ proposal_id: 42, decision: "other", reason_text: "road closed" });
  });

  it("edit sends only changed keys", async () => {
    const { f } = setup({ ok: true, flight_id: "F-8" });
    fireEvent.click(screen.getByRole("button", { name: "Edit, then approve" }));
    fireEvent.change(screen.getByLabelText("Quantity water"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve edited" }));
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(body(f)).toEqual({ proposal_id: 42, decision: "approve", changes: { items: { water: 3, med: 2 } } });
  });

  it("already_decided shows the message", async () => {
    const { onDone } = setup({ error: "already_decided", message: "approved in the IDE" });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Decided elsewhere: approved in the IDE"));
    expect(onDone).toHaveBeenCalled();
  });
});

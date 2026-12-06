import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProposalPanel, ProposalResources } from "@/components/monitor/ProposalCard";
import { fixtureSnapshot } from "@/monitor/fixture";

afterEach(() => vi.unstubAllGlobals());

const proposal = fixtureSnapshot.proposals[0];

function setup(response: Response) {
  const fetcher = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetcher);
  const refresh = vi.fn().mockResolvedValue(undefined);
  render(<ProposalPanel proposals={[proposal]} refresh={refresh} stale={false} />);
  return { fetcher, refresh };
}

it("approves a proposal and shows the flight", async () => {
  const { fetcher, refresh } = setup(Response.json({ ok: true, flight_id: "F-7" }));
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect(await screen.findByText("Approved · flight F-7")).toBeVisible();
  expect(fetcher).toHaveBeenCalledWith(
    "/api/decide",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ proposal_id: proposal.id, decision: "approve" }),
    }),
  );
  expect(refresh).toHaveBeenCalledOnce();
});

it("needs a note for Other and sends it", async () => {
  const { fetcher } = setup(Response.json({ ok: true }));
  fireEvent.click(screen.getByRole("button", { name: "Reject…" }));
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "other" } });
  const submit = screen.getByRole("button", { name: "Reject proposal" });
  expect(submit).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Note"), { target: { value: "wind too strong" } });
  expect(submit).toBeEnabled();
  fireEvent.click(submit);
  expect(await screen.findByText("Rejected (Other).")).toBeVisible();
  expect(fetcher).toHaveBeenCalledWith(
    "/api/decide",
    expect.objectContaining({
      body: JSON.stringify({
        proposal_id: proposal.id,
        decision: "other",
        reason_text: "wind too strong",
      }),
    }),
  );
});

it("shows an already_decided conflict and refreshes", async () => {
  const { refresh } = setup(
    Response.json(
      { error: "already_decided", message: "proposal_rejected via ide at 14:41" },
      { status: 409 },
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("proposal_rejected via ide at 14:41");
  expect(refresh).toHaveBeenCalledOnce();
});

describe("Edit & approve", () => {
  function setupEdit(response: Response) {
    const fetcher = vi.fn().mockResolvedValue(response);
    vi.stubGlobal("fetch", fetcher);
    const refresh = vi.fn().mockResolvedValue(undefined);
    render(
      <ProposalResources value={{ fleet: fixtureSnapshot.fleet, spools: fixtureSnapshot.spools }}>
        <ProposalPanel proposals={[proposal]} refresh={refresh} stale={false} />
      </ProposalResources>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit & approve" }));
    return { fetcher, refresh };
  }
  const sentBody = (fetcher: ReturnType<typeof vi.fn>) =>
    JSON.parse((fetcher.mock.calls[0]?.[1] as { body: string }).body);
  const [first = "", second = ""] = Object.keys(proposal.items);

  it("offers only ready drones and spools in stock, plus the proposal's own", () => {
    setupEdit(Response.json({ ok: true }));
    const values = (label: string) =>
      Array.from(screen.getByLabelText(label).querySelectorAll("option")).map((o) => o.value);
    expect(values("Drone")).toEqual(["D-1", "D-2"]);
    expect(values("Spool")).toEqual(["fiber-10", "fiber-15"]);
  });

  it("sends only the changed keys and drops zero quantities", async () => {
    const { fetcher, refresh } = setupEdit(Response.json({ ok: true, flight_id: "F-8" }));
    fireEvent.change(screen.getByLabelText("Drone"), { target: { value: "D-2" } });
    fireEvent.change(screen.getByLabelText(new RegExp(first)), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve with changes" }));
    expect(await screen.findByText("Approved · flight F-8")).toBeVisible();
    expect(sentBody(fetcher)).toEqual({
      proposal_id: proposal.id,
      decision: "approve",
      changes: { drone_id: "D-2", items: { [second]: proposal.items[second] } },
    });
    expect(refresh).toHaveBeenCalledOnce();
  });

  it("sends no changes when nothing differs", async () => {
    const { fetcher } = setupEdit(Response.json({ ok: true, flight_id: "F-9" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve with changes" }));
    await screen.findByText("Approved · flight F-9");
    expect(sentBody(fetcher)).toEqual({ proposal_id: proposal.id, decision: "approve" });
  });

  it("shows a store refusal inline", async () => {
    setupEdit(
      Response.json({ error: "drone_not_ready", message: "D-2 is maintenance" }, { status: 409 }),
    );
    fireEvent.change(screen.getByLabelText("Drone"), { target: { value: "D-2" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve with changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("D-2 is maintenance");
  });

  it("blocks an empty load", () => {
    setupEdit(Response.json({ ok: true }));
    for (const sku of Object.keys(proposal.items)) {
      fireEvent.change(screen.getByLabelText(new RegExp(sku)), { target: { value: "0" } });
    }
    expect(screen.getByRole("button", { name: "Approve with changes" })).toBeDisabled();
  });
});

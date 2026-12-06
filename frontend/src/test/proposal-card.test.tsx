import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { ProposalPanel } from "@/components/monitor/ProposalCard";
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

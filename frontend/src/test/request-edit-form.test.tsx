import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { RequestEditForm, repeatTarget } from "@/components/monitor/RequestEditForm";
import { fixtureSnapshot } from "@/monitor/fixture";
import type { ResupplyRequest } from "@/monitor/types";

afterEach(() => vi.unstubAllGlobals());

const open = fixtureSnapshot.requests.find((r) => r.status === "open") as ResupplyRequest;
const clarifying = fixtureSnapshot.requests.find(
  (r) => r.status === "needs_clarification",
) as ResupplyRequest;

function setup(request: ResupplyRequest, response: Response) {
  const fetcher = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetcher);
  const refresh = vi.fn().mockResolvedValue(undefined);
  render(
    <RequestEditForm
      snapshot={fixtureSnapshot}
      request={request}
      refresh={refresh}
      stale={false}
    />,
  );
  return { fetcher, refresh };
}

const sent = (fetcher: ReturnType<typeof vi.fn>) =>
  JSON.parse((fetcher.mock.calls[0][1] as { body: string }).body);

it("sends only the changed keys of an edit", async () => {
  const { fetcher, refresh } = setup(open, Response.json({ ok: true, state: "open" }));
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Casualties"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "sender corrected" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(`Saved ${open.id}.`)).toBeVisible();
  expect(fetcher).toHaveBeenCalledWith(
    "/api/edit-request",
    expect.objectContaining({ method: "POST" }),
  );
  expect(sent(fetcher)).toEqual({
    action: "edit",
    request_id: open.id,
    changes: { casualties: 3 },
    reason_text: "sender corrected",
  });
  expect(refresh).toHaveBeenCalledOnce();
});

it("sends items with a blank quantity as null", async () => {
  const { fetcher } = setup(open, Response.json({ ok: true }));
  const first = open.items[0];
  fireEvent.change(screen.getByLabelText("Quantity 1 (blank if unknown)"), {
    target: { value: "" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await screen.findByRole("status");
  expect(sent(fetcher).changes.items[0]).toEqual({ sku: first.key, quantity: null });
});

it("prefills unclear items as blank rows and confirms as is", async () => {
  const { fetcher } = setup(clarifying, Response.json({ ok: true, state: "open" }));
  const unclear = clarifying.unclearItems[0];
  expect(screen.getByLabelText(`Item ${clarifying.items.length + 1}`)).toHaveValue(unclear.key);
  expect(
    screen.getByLabelText(`Quantity ${clarifying.items.length + 1} (blank if unknown)`),
  ).toHaveValue(null);
  fireEvent.click(screen.getByRole("button", { name: "Confirm as is" }));
  await screen.findByText(`Confirmed ${clarifying.id} as is.`);
  expect(sent(fetcher)).toEqual({ action: "edit", request_id: clarifying.id, changes: {} });
});

it("merges into the request named by a possible-repeat question", async () => {
  const repeat: ResupplyRequest = {
    ...clarifying,
    clarification: {
      missingField: "details",
      draftQuestion: "Possible repeat of R-1.2 (4 min ago). Confirm?",
      draftedAt: clarifying.receivedAt,
    },
  };
  expect(repeatTarget(repeat)).toBe("R-1.2");
  const { fetcher } = setup(repeat, Response.json({ ok: true }));
  expect(screen.getByLabelText("Merge into request")).toHaveValue("R-1.2");
  fireEvent.click(screen.getByRole("button", { name: "Merge into…" }));
  await screen.findByText(`Merged ${repeat.id} into R-1.2.`);
  expect(sent(fetcher)).toEqual({ action: "merge", request_id: repeat.id, into: "R-1.2" });
});

it("needs a reason to cancel and sends it", async () => {
  const { fetcher } = setup(open, Response.json({ ok: true, state: "closed" }));
  const cancel = screen.getByRole("button", { name: "Cancel request" });
  expect(cancel).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "duplicate of R-6" } });
  fireEvent.click(cancel);
  await screen.findByText(`Cancelled ${open.id}.`);
  expect(sent(fetcher)).toEqual({
    action: "cancel",
    request_id: open.id,
    reason_text: "duplicate of R-6",
  });
});

it("shows the store's error message and refreshes on a conflict", async () => {
  const { refresh } = setup(
    open,
    Response.json({ error: "below_sent", message: "tourniquet: 2 < 4 sent" }, { status: 409 }),
  );
  fireEvent.change(screen.getByLabelText("Casualties"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("tourniquet: 2 < 4 sent");
  expect(refresh).toHaveBeenCalledOnce();
});

it("shows a validation error without refreshing", async () => {
  const { refresh } = setup(
    open,
    Response.json({ error: "bad_quantity", message: "bandage: 0" }, { status: 422 }),
  );
  fireEvent.change(screen.getByLabelText("Casualties"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("bandage: 0");
  expect(refresh).not.toHaveBeenCalled();
});

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { FailedInbox } from "@/components/monitor/FailedInbox";
import { fixtureSnapshot } from "@/monitor/fixture";

afterEach(() => vi.unstubAllGlobals());

it("requires a target for repeats and refreshes the inbox on conflict", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValue(Response.json({ error: "inbox_not_failed" }, { status: 409 }));
  vi.stubGlobal("fetch", fetcher);
  const refresh = vi.fn().mockResolvedValue(undefined);
  const request = fixtureSnapshot.requests.find((row) => row.status === "open");
  if (!request) throw new Error("The fixture needs an open request");
  render(
    <FailedInbox
      inbox={{
        messages: [
          { id: 1, text: "Need water", error: "bad extraction", receivedAt: request.receivedAt },
        ],
        catalog: [{ key: "water_l", name: "Water", singular: "Water", unit: "L" }],
      }}
      requests={[request]}
      refresh={refresh}
      stale={false}
    />,
  );
  fireEvent.change(screen.getByLabelText("Save as"), { target: { value: "repeat" } });
  const target = screen.getByLabelText<HTMLSelectElement>("Existing request");
  expect(target.value).toBe("");
  expect(target.required).toBe(true);
  fireEvent.change(target, { target: { value: request.id } });
  fireEvent.change(screen.getByLabelText("Item"), { target: { value: "water_l" } });
  fireEvent.change(screen.getByLabelText("Quantity (blank if unknown)"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save request" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This inbox message is no longer available.",
  );
  expect(refresh).toHaveBeenCalledOnce();
  expect(fetcher).toHaveBeenCalledWith(
    "/api/failed-inbox",
    expect.objectContaining({
      method: "POST",
      body: expect.stringContaining(`"requestId":"${request.id}"`),
    }),
  );
});

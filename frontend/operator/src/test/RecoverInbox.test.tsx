// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RecoverInbox } from "../components/RecoverInbox";
import { REQUESTS } from "../lib/demo";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const row = { id: 7, text: "uh need... [static]", error: "no item recognised", receivedAt: "2026-12-06T10:00:00Z" };
const catalog = [{ sku: "water", name: "Water", unit: "L" }];

function setup(reply: unknown) {
  const fetchMock = vi.fn().mockResolvedValue({ json: async () => reply });
  vi.stubGlobal("fetch", fetchMock);
  const onDone = vi.fn();
  render(<RecoverInbox row={row} requests={REQUESTS} catalog={catalog} disabled={false} onDone={onDone} onClose={() => {}} />);
  return { fetchMock, onDone };
}

describe("RecoverInbox", () => {
  it("posts the right body and shows the new id", async () => {
    const { fetchMock, onDone } = setup({ request_id: "R-99" });
    fireEvent.change(screen.getByLabelText("Save as"), { target: { value: "new" } });
    fireEvent.change(screen.getByLabelText("Sender"), { target: { value: "Oak-7" } });
    fireEvent.change(screen.getByLabelText("Item"), { target: { value: "water" } });
    fireEvent.change(screen.getByLabelText(/Quantity/), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Place x (km)"), { target: { value: "1.5" } });
    fireEvent.change(screen.getByLabelText("Place y (km)"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(fetchMock.mock.calls[0][0]).toBe("/api/recover-inbox");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      inboxId: 7,
      target: "new",
      sender: "Oak-7",
      items: [{ sku: "water", quantity: 4 }],
      place: { x_km: 1.5, y_km: 2 },
    });
    expect(screen.getByText("Saved as R-99")).toBeTruthy();
  });

  it("requires a target choice", () => {
    const { fetchMock } = setup({});
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toMatch(/Choose a target/);
  });

  it("shows the store error", async () => {
    setup({ error: "inbox_not_failed", message: "M-7 is done" });
    fireEvent.change(screen.getByLabelText("Save as"), { target: { value: "new" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("inbox_not_failed: M-7 is done"));
  });
});

// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RequestEdit } from "../components/RequestEdit";
import { REQUESTS } from "../lib/demo";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const catalog = [{ sku: "water", name: "Water", unit: "L" }];
const r = REQUESTS.find((x) => x.place && x.needs.length)!;

function setup(reply: unknown) {
  const fetchMock = vi.fn().mockResolvedValue({ json: async () => reply });
  vi.stubGlobal("fetch", fetchMock);
  const onDone = vi.fn();
  render(<RequestEdit request={r} requests={REQUESTS} catalog={catalog} disabled={false} onDone={onDone} />);
  fireEvent.click(screen.getByRole("button", { name: "Edit request" }));
  return { fetchMock, onDone };
}
const body = (m: ReturnType<typeof vi.fn>) => JSON.parse(m.mock.calls[0][1].body);

describe("RequestEdit", () => {
  it("sends only the changed keys", async () => {
    const { fetchMock, onDone } = setup({ ok: true });
    fireEvent.change(screen.getByLabelText("Casualties"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "radio" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(fetchMock.mock.calls[0][0]).toBe("/api/edit-request");
    expect(body(fetchMock)).toEqual({ action: "edit", request_id: r.id, changes: { casualties: 9 }, reason_text: "radio" });
  });

  it("merges and shows a refusal", async () => {
    const { fetchMock } = setup({ error: "merge_in_flight", message: "flight underway" });
    const other = REQUESTS.find((x) => x.id !== r.id && x.state !== "closed")!;
    fireEvent.change(screen.getByLabelText("Merge into"), { target: { value: other.id } });
    fireEvent.click(screen.getByRole("button", { name: "Merge" }));
    expect((await screen.findByRole("alert")).textContent).toContain("merge_in_flight: flight underway");
    expect(body(fetchMock)).toEqual({ action: "merge", request_id: r.id, into: other.id });
  });

  it("cancel needs a reason", async () => {
    const { fetchMock } = setup({ ok: true });
    fireEvent.click(screen.getByRole("button", { name: "Cancel request" }));
    expect(fetchMock).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "duplicate" } });
    fireEvent.click(screen.getByRole("button", { name: "Cancel request" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(body(fetchMock)).toEqual({ action: "cancel", request_id: r.id, reason_text: "duplicate" });
  });
});

// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Drones } from "../components/Drones";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const drones = [
  { id: "D-1", status: "ready" },
  { id: "D-2", status: "maintenance" },
  { id: "D-3", status: "in_flight" },
];

function setup(reply: unknown, props: { stale?: boolean; demo?: boolean } = {}) {
  const fetchMock = vi.fn().mockResolvedValue({ json: async () => reply });
  vi.stubGlobal("fetch", fetchMock);
  const onDone = vi.fn();
  render(<Drones drones={drones} stale={props.stale ?? false} demo={props.demo ?? false} onDone={onDone} />);
  return { fetchMock, onDone };
}
const body = (m: ReturnType<typeof vi.fn>) => JSON.parse(m.mock.calls[0][1].body);

describe("Drones", () => {
  it("takes a ready drone out with a reason", async () => {
    const { fetchMock, onDone } = setup({ ok: true, text: "D-1 maintenance" });
    fireEvent.click(screen.getByRole("button", { name: "Take out…" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "motor" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(body(fetchMock)).toEqual({ command: "drone", drone_id: "D-1", status: "maintenance", reason: "motor" });
    expect(screen.getByText("D-1 maintenance")).toBeTruthy();
  });

  it("brings a drone back; in-flight has no button", async () => {
    const { fetchMock } = setup({ ok: true });
    expect(screen.getAllByRole("button").length).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Bring back" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(body(fetchMock)).toEqual({ command: "drone", drone_id: "D-2", status: "ready" });
  });

  it("shows the error and disables when stale", async () => {
    setup({ ok: false, error: "refused", message: "D-2 is in_flight" });
    fireEvent.click(screen.getByRole("button", { name: "Bring back" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("refused: D-2 is in_flight"));
    cleanup();
    setup({}, { stale: true });
    expect((screen.getByRole("button", { name: "Bring back" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

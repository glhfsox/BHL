// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FlightReport } from "../components/FlightReport";
import { Details } from "../components/Details";
import { REQUESTS } from "../lib/demo";
import { replyText } from "../lib/api";
import type { Snapshot } from "../lib/api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function snap(source: "store" | "demo" = "store"): Snapshot {
  return { source, takenAt: "", requests: [], proposals: [], inbox: [], catalog: [], drones: [], spoolTypes: [], failedInbox: [], agent: { roundRunning: false, lastOutput: [] } };
}
function mockFetch(reply: unknown) {
  const f = vi.fn().mockResolvedValue({ json: async () => reply });
  vi.stubGlobal("fetch", f);
  return f;
}
const body = (f: ReturnType<typeof vi.fn>) => JSON.parse(f.mock.calls[0][1].body);

describe("outcome and hold", () => {
  const flight = REQUESTS.flatMap((r) => r.flights.map((f) => ({ r, f }))).find((x) => x.f.status === "Overdue" || x.f.status === "In flight")!;

  it("reports delivered", async () => {
    const f = mockFetch({ ok: true, text: "ok" });
    const onDone = vi.fn();
    render(<FlightReport flight={flight.f} request={flight.r} onBack={() => {}} stale={false} demo={false} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: "Delivered" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(body(f)).toEqual({ command: "outcome", flight_id: flight.f.id, outcome: "delivered" });
  });

  it("reports lost with a cause", async () => {
    const f = mockFetch({ ok: true });
    render(<FlightReport flight={flight.f} request={flight.r} onBack={() => {}} stale={false} demo={false} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Lost…" }));
    fireEvent.change(screen.getByLabelText("Cause"), { target: { value: "shot_down" } });
    fireEvent.click(screen.getByRole("button", { name: "Report lost" }));
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(body(f)).toEqual({ command: "outcome", flight_id: flight.f.id, outcome: "lost", cause: "shot_down" });
  });

  it("hold requires a reason", async () => {
    const f = mockFetch({ ok: true });
    const r = REQUESTS.find((x) => x.state !== "closed" && !x.held)!;
    render(<Details request={r} snapshot={snap()} requests={REQUESTS} stale={false} onDone={() => {}} onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Hold…" }));
    const go = screen.getByRole("button", { name: "Hold request" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "wrong place" } });
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(body(f)).toEqual({ command: "hold", request_id: r.id, reason_text: "wrong place" });
  });
});

describe("replyText", () => {
  it("names an agent error", () => {
    expect(replyText({ ok: false, error: "agent_unavailable" }).text).toMatch(/not available/);
    expect(replyText({ ok: true }).text).toBe("Done.");
  });
});

// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("opens the details of a request clicked on the map", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /R-17 Cedar-6/ }));
    const details = screen.getByRole("complementary", { name: "Details" });
    expect(within(details).getByText("R-17 / Cedar-6")).toBeTruthy();
    expect(within(details).getByText("#2 in the queue")).toBeTruthy();
  });

  it("lists requests without a location and opens them", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "▲ R-15 Oak-7" }));
    expect(screen.getByText("R-15 / Oak-7")).toBeTruthy();
  });

  it("filters the queue", () => {
    render(<App />);
    const queue = screen.getByRole("region", { name: "Priority queue" });
    expect(within(queue).getAllByRole("row")).toHaveLength(1 + 8);
    fireEvent.click(within(queue).getByRole("button", { name: "Held 1" }));
    expect(within(queue).getAllByRole("row")).toHaveLength(1 + 1);
  });

  it("opens a flight report from View report and goes back", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /R-17 Cedar-6/ }));
    const details = screen.getByRole("complementary", { name: "Details" });
    fireEvent.click(within(details).getByRole("button", { name: "View report" }));
    expect(within(details).getByText("Flight F-5")).toBeTruthy();
    expect(within(details).getByText("Lost · fiber break")).toBeTruthy();
    expect(within(details).getByText("1 of 2")).toBeTruthy();
    fireEvent.click(within(details).getByRole("button", { name: "← R-17 / Cedar-6" }));
    expect(within(details).getByText("R-17 / Cedar-6")).toBeTruthy();
  });

  it("falls back to demo data when the API fails", () => {
    render(<App />);
    expect(screen.getAllByText(/Demo data/).length).toBeGreaterThan(0);
    expect(screen.getByRole("banner").textContent).toMatch(/Demo data/);
  });

  it("does not show a score", () => {
    render(<App />);
    expect(screen.queryByText(/score/i)).toBeNull();
  });

  it("moves the map when dragged, not when clicked", () => {
    render(<App />);
    const map = screen.getByLabelText(/Drag to move/);
    const stage = map.querySelector<HTMLElement>(".map-stage")!;
    const before = stage.style.left;
    fireEvent.pointerDown(map, { button: 0, clientX: 100, clientY: 100, pointerId: 1 });
    fireEvent.pointerMove(map, { clientX: 160, clientY: 130, pointerId: 1 });
    fireEvent.pointerUp(map, { pointerId: 1 });
    expect(stage.style.left).not.toBe(before);
  });
});

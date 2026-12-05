import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { RequestGrid } from "@/components/monitor/RequestGrid";
import { fixtureSnapshot } from "@/monitor/fixture";

it("places every located request inside the map for negative and far coordinates", () => {
  const base = fixtureSnapshot.requests[0];
  if (!base) throw new Error("The fixture needs a request");
  const spots: [number, number][] = [
    [-7.5, -12.2],
    [0, 0],
    [15.4, 22.9],
    [-30, 9.5],
  ];
  const requests = spots.map(([xKm, yKm], i) => ({
    ...base,
    id: `T-${i}`,
    location: { xKm, yKm, label: `spot ${i}`, source: null },
  }));
  render(
    <RequestGrid
      requests={requests}
      flights={[]}
      selectedId="T-0"
      onSelect={() => {}}
      map={{
        post: { xKm: 2, yKm: -3 },
        landmarks: [{ name: "Ridge", xKm: 40, yKm: -20, note: null }],
      }}
    />,
  );
  for (const request of requests) {
    const button = screen.getByRole("button", { name: new RegExp(`^${request.id} `) });
    for (const value of [button.style.left, button.style.top]) {
      const pct = parseFloat(value);
      expect(value.endsWith("%")).toBe(true);
      expect(pct).toBeGreaterThan(0);
      expect(pct).toBeLessThan(100);
    }
  }
  for (const landmark of screen.getAllByTestId("landmark")) {
    expect(parseFloat(landmark.style.left)).toBeLessThan(100);
    expect(parseFloat(landmark.style.top)).toBeGreaterThan(0);
  }
});

import { describe, expect, it } from "vitest";

import { FLIGHT_STATUS_LABEL, attentionFor, itemBreakdown } from "@/monitor/derive";
import { fixtureSnapshot } from "@/monitor/fixture";

const { requests, flights, audit } = fixtureSnapshot;
const request = (id: string) => {
  const found = requests.find((r) => r.id === id);
  if (!found) throw new Error(`missing ${id}`);
  return found;
};
const line = (id: string, key: string) => {
  const found = itemBreakdown(request(id), flights).find((l) => l.item.key === key);
  if (!found) throw new Error(`missing ${id}/${key}`);
  return found;
};

describe("resupply accounting", () => {
  it("keeps R-12 open with 2 tourniquets and 2 litres needed after F-07 dropped 4 and 2", () => {
    expect(request("R-12").status).toBe("open");
    expect(request("R-12").message.text).toContain("need six tourniquets and four litres of water");
    expect(flights.find((f) => f.id === "F-07")?.status).toBe("delivered");
    expect(line("R-12", "tourniquets")).toMatchObject({
      requested: 6,
      delivered: 4,
      inFlight: 0,
      needed: 2,
    });
    expect(line("R-12", "water")).toMatchObject({
      requested: 4,
      delivered: 2,
      inFlight: 0,
      needed: 2,
    });
  });

  it("keeps an overdue flight's load in flight, never delivered", () => {
    expect(FLIGHT_STATUS_LABEL.overdue).toBe("Overdue · awaiting report");
    expect(attentionFor(request("R-11"), flights)).toBe("overdue");
    expect(line("R-11", "splints")).toMatchObject({ delivered: 0, inFlight: 3, needed: 0 });
    expect(line("R-11", "water")).toMatchObject({ delivered: 0, inFlight: 8, needed: 0 });
  });

  it("needs the full quantity again after a lost flight", () => {
    expect(request("R-10").status).toBe("open");
    expect(attentionFor(request("R-10"), flights)).toBe("lost");
    expect(line("R-10", "dressings")).toMatchObject({ delivered: 0, inFlight: 0, needed: 10 });
    expect(line("R-10", "batteries")).toMatchObject({ delivered: 0, inFlight: 0, needed: 2 });
  });

  it("quotes only exact words from the radio message", () => {
    for (const r of requests)
      for (const field of r.evidence)
        if (field.quote !== null) expect(r.message.text).toContain(field.quote);
  });

  it("links every audit event to the one before it", () => {
    audit.forEach((event, index) => {
      if (index > 0) expect(event.prevHash).toBe(audit[index - 1]?.hash);
    });
  });
});

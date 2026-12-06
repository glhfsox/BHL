import { describe, expect, it } from "vitest";
import { REQUESTS } from "../lib/demo";
import { distanceKm, rankQueue, score, SPOOL_REACH, stillNeededText } from "../lib/queue";
import type { Request } from "../lib/types";

const base = REQUESTS[0];
const req = (over: Partial<Request>): Request => ({ ...base, held: undefined, attention: undefined, ...over });

describe("score (data/kb/triage.md)", () => {
  it("adds urgency, casualties and waiting", () => {
    expect(score(req({ urgency: "life_saving", casualties: 2, waitingMin: 14 }))).toBe(127);
  });
  it("caps casualties at 50 and waiting at 60", () => {
    expect(score(req({ urgency: "other", casualties: 9, waitingMin: 500 }))).toBe(10 + 50 + 60);
  });
});

describe("rankQueue", () => {
  it("leaves closed requests out and ranks the rest most urgent first", () => {
    const ids = rankQueue(REQUESTS).map((x) => x.request.id);
    expect(ids).toEqual(["R-12", "R-17", "R-15", "R-16", "R-19", "R-08", "R-14", "R-18"]);
  });
  it("puts the one received first ahead on equal scores", () => {
    const a = req({ id: "A", urgency: "ammunition", casualties: 1, waitingMin: 10 }); // 60 + 10 + 5
    const b = req({ id: "B", urgency: "ammunition", casualties: 0, waitingMin: 30 }); // 60 + 0 + 15
    expect(rankQueue([a, b]).map((x) => [x.request.id, x.rank])).toEqual([["B", 1], ["A", 2]]);
  });
});

describe("texts and geometry", () => {
  it("lists only what is still needed, with units", () => {
    expect(stillNeededText(REQUESTS[0])).toBe("4 tourniquets, 4 pressure bandages");
    expect(stillNeededText(REQUESTS.find((r) => r.id === "R-18")!)).toBe("10 L water");
    expect(stillNeededText(REQUESTS.find((r) => r.id === "R-08")!)).toBe("1 ammo box");
  });
  it("says a request waits for a quantity when nothing clear is left", () => {
    expect(stillNeededText(REQUESTS.find((r) => r.id === "R-16")!)).toBe("waiting for a quantity");
  });
  it("measures straight-line distance from the post", () => {
    expect(distanceKm(REQUESTS[0])!).toBeCloseTo(7.41, 2);
    expect(distanceKm(REQUESTS.find((r) => r.id === "R-15")!)).toBeUndefined();
  });
  it("draws fiber reach as spool length over slack 1.2", () => {
    expect(SPOOL_REACH.map((s) => s.reachKm.toFixed(1))).toEqual(["4.2", "8.3"]);
  });
});

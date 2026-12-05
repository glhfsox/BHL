// The dashboard reads through SnapshotSource only, and only on the server (loadSnapshot),
// so a source may read the local SQLite file. To connect the agent's shared store later,
// add another read-only implementation here and return it from getSnapshotSource;
// nothing else needs to change.
import { queryOptions } from "@tanstack/react-query";
import { createServerFn } from "@tanstack/react-start";

import { STALE_LAST_ATTEMPT_AT, fixtureSnapshot } from "./fixture";
import type { SnapshotResult } from "./types";

export type DemoState = "fresh" | "stale";

export interface SnapshotSource {
  /** Read-only: returns the last successful snapshot and whether it is current. */
  load(): Promise<SnapshotResult>;
}

/** Integration target: a change in the store should be visible within this time. */
export const REFRESH_TARGET_MS = 5000;

export function toDemoState(value: string): DemoState {
  return value === "stale" ? "stale" : "fresh";
}

function createFixtureSource(state: DemoState): SnapshotSource {
  return {
    load: async () =>
      state === "stale"
        ? {
            snapshot: fixtureSnapshot,
            freshness: {
              state: "stale",
              lastAttemptAt: STALE_LAST_ATTEMPT_AT,
              reason: "local store not reachable (simulated)",
            },
          }
        : { snapshot: fixtureSnapshot, freshness: { state: "fresh" } },
  };
}

export function getSnapshotSource(state: DemoState): SnapshotSource {
  return createFixtureSource(state);
}

const loadSnapshot = createServerFn({ method: "GET" })
  .inputValidator((value: string) => toDemoState(value))
  .handler(({ data }) => getSnapshotSource(data).load());

export const snapshotQueryOptions = (state: DemoState) =>
  queryOptions({
    queryKey: ["snapshot", state],
    queryFn: () => loadSnapshot({ data: state }),
    refetchInterval: REFRESH_TARGET_MS,
    staleTime: REFRESH_TARGET_MS,
  });

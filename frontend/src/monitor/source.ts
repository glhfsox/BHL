// The dashboard reads through SnapshotSource only, and only on the server (loadSnapshot),
// so a source may read the local SQLite file. getSnapshotSource picks one:
//   ?data=stale                   simulated stale demo (fixture)
//   BHL_DASHBOARD_SOURCE=sqlite   the agent's shared store (./sqlite-source.ts)
//   BHL_DASHBOARD_SOURCE=fixture  the bundled fixture
//   unset                         the store when its file exists, else the fixture
// The SQLite module is imported dynamically so node:sqlite never reaches the client bundle.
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

let sqliteSource: SnapshotSource | null = null;

export async function getSnapshotSource(state: DemoState): Promise<SnapshotSource> {
  if (state === "stale") return createFixtureSource(state);
  const mode = process.env.BHL_DASHBOARD_SOURCE;
  if (mode === "fixture") return createFixtureSource(state);
  const sqlite = await import("./sqlite-source");
  if (mode === "sqlite" || (!mode && sqlite.dbFileExists())) {
    // One instance, so its last-good snapshot survives between polls.
    return (sqliteSource ??= sqlite.createSqliteSource());
  }
  return createFixtureSource(state);
}

const loadSnapshot = createServerFn({ method: "GET" })
  .inputValidator((value: string) => toDemoState(value))
  .handler(async ({ data }) => (await getSnapshotSource(data)).load());

export const snapshotQueryOptions = (state: DemoState) =>
  queryOptions({
    queryKey: ["snapshot", state],
    queryFn: () => loadSnapshot({ data: state }),
    refetchInterval: REFRESH_TARGET_MS,
    staleTime: REFRESH_TARGET_MS,
  });

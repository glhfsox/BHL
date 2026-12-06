import { useCallback, useEffect, useRef, useState } from "react";
import { fetchSnapshot } from "./api";
import type { Snapshot } from "./api";
import { INBOX, REQUESTS } from "./demo";

export const POLL_MS = 3000;

function demoSnapshot(): Snapshot {
  return {
    source: "demo",
    takenAt: new Date().toISOString(),
    requests: REQUESTS,
    proposals: [],
    inbox: INBOX,
    catalog: [],
    drones: [],
    spoolTypes: [],
    failedInbox: [],
    agent: { roundRunning: false, lastOutput: [] },
  };
}

/** Polls the local API every 3 s. A failed poll keeps the last data and marks it stale; with no data ever, the demo data. */
export function useSnapshot(): { snapshot: Snapshot; stale: boolean; refresh: () => void } {
  const [snapshot, setSnapshot] = useState<Snapshot>(demoSnapshot);
  const [stale, setStale] = useState(false);
  const loaded = useRef(false);
  const alive = useRef(true);

  const refresh = useCallback(() => {
    fetchSnapshot().then(
      (s) => {
        if (!alive.current) return;
        loaded.current = true;
        setSnapshot(s);
        setStale(false);
      },
      () => {
        if (!alive.current) return;
        // Keep the last data; before the first load the demo data stays.
        setStale(loaded.current);
      },
    );
  }, []);

  useEffect(() => {
    alive.current = true;
    refresh();
    const t = setInterval(refresh, POLL_MS);
    return () => {
      alive.current = false;
      clearInterval(t);
    };
  }, [refresh]);

  return { snapshot, stale, refresh };
}

import { AlertCircle } from "lucide-react";
import { formatTimeSec } from "@/monitor/derive";
import type { SnapshotResult } from "@/monitor/types";

/** Shown across the top of the map when the last refresh failed. */
export function StaleBanner({ result }: { result: SnapshotResult }) {
  const { freshness } = result;
  if (freshness.state !== "stale") return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-2 gap-y-0.5 border-b border-border bg-secondary px-4 py-2 text-xs text-foreground shadow-md"
    >
      <AlertCircle aria-hidden="true" size={14} />
      <strong className="font-semibold">Stale snapshot</strong>
      <span className="text-muted-foreground">
        Refresh failed at {formatTimeSec(freshness.lastAttemptAt)}: {freshness.reason}
      </span>
    </div>
  );
}

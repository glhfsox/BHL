import { Tag } from "./bits";
import { cn } from "@/lib/utils";
import { formatDateTime, formatTimeSec } from "@/monitor/derive";
import type { DemoState } from "@/monitor/source";
import type { SnapshotResult } from "@/monitor/types";

const STATES: { value: DemoState; label: string }[] = [
  { value: "fresh", label: "Fresh snapshot" },
  { value: "stale", label: "Stale demo" },
];

export function MonitorHeader({
  result,
  demoState,
  onDemoState,
}: {
  result: SnapshotResult;
  demoState: DemoState;
  onDemoState: (state: DemoState) => void;
}) {
  const { snapshot, freshness } = result;
  const stale = freshness.state === "stale";
  return (
    <header className="border-b border-border bg-card">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h1 className="text-[15px] font-semibold tracking-tight">BHL Resupply Monitor</h1>
          <Tag>Demo data</Tag>
          <Tag>Read only</Tag>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 sm:ml-auto">
          <p className="flex flex-wrap items-center gap-x-2 text-[12px] text-muted-foreground">
            <span>{stale ? "Last successful snapshot" : "Snapshot"}</span>
            <time dateTime={snapshot.takenAt} className="font-medium text-foreground">
              {formatDateTime(snapshot.takenAt)}
            </time>
            {stale ? <Tag tone="warning">Stale</Tag> : <Tag>Current</Tag>}
          </p>
          <div
            role="group"
            aria-label="Demo state"
            className="flex overflow-hidden rounded-[3px] border border-border"
          >
            {STATES.map((state) => (
              <button
                key={state.value}
                type="button"
                aria-pressed={demoState === state.value}
                onClick={() => onDemoState(state.value)}
                className={cn(
                  "h-6 px-2 text-[12px] focus-visible:-outline-offset-2",
                  demoState === state.value
                    ? "bg-primary/15 font-medium text-primary"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground",
                )}
              >
                {state.label}
              </button>
            ))}
          </div>
        </div>
      </div>
      {freshness.state === "stale" && (
        <div
          role="status"
          className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 border-t border-warning/40 bg-warning/10 px-3 py-1.5 text-[12px]"
        >
          <strong className="font-semibold text-warning">Data may be out of date</strong>
          <span className="text-foreground">
            Showing the last successful snapshot from {formatDateTime(snapshot.takenAt)}. Refresh
            attempt at {formatTimeSec(freshness.lastAttemptAt)} failed: {freshness.reason}.
          </span>
        </div>
      )}
    </header>
  );
}

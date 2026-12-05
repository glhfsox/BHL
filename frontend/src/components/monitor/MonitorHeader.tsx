import { AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatDateTime, formatTimeSec } from "@/monitor/derive";
import type { DemoState } from "@/monitor/source";
import type { SnapshotResult } from "@/monitor/types";

const STATES: { value: DemoState; label: string }[] = [
  { value: "fresh", label: "Fresh" },
  { value: "stale", label: "Stale" },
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
  return (
    <header className="border-b border-border bg-primary text-primary-foreground">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 px-4 py-4 sm:px-6 sm:py-5">
        <h1 className="font-display flex items-center gap-2.5 text-[clamp(1.5rem,4vw,2.25rem)] leading-tight font-bold tracking-tight">
          <img src="/eleos.png" width={32} height={32} alt="" className="shrink-0" />
          ELEOS
        </h1>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 sm:ml-auto">
          <time dateTime={snapshot.takenAt} className="text-[12px] text-primary-foreground/75">
            {formatDateTime(snapshot.takenAt)}
          </time>
          <div
            role="group"
            aria-label="Demo state"
            className="flex items-center rounded-sm border border-primary-foreground/40 p-0.5"
          >
            <span className="px-2 text-[11px] text-primary-foreground/75">Demo</span>
            {STATES.map((state) => (
              <button
                key={state.value}
                type="button"
                aria-pressed={demoState === state.value}
                onClick={() => onDemoState(state.value)}
                className={cn(
                  "h-10 rounded-sm px-3 text-[12px] focus-visible:outline-primary-foreground sm:h-8",
                  demoState === state.value
                    ? "bg-primary-foreground font-medium text-primary focus-visible:outline-primary"
                    : "hover:bg-primary-foreground/15",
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
          className="flex flex-wrap items-center gap-x-2 gap-y-0.5 border-t border-border bg-secondary px-4 py-2 text-[12px] text-foreground sm:px-6"
        >
          <AlertCircle aria-hidden="true" size={14} />
          <strong className="font-semibold">Stale snapshot</strong>
          <span className="text-muted-foreground">
            Refresh failed at {formatTimeSec(freshness.lastAttemptAt)}: {freshness.reason}
          </span>
        </div>
      )}
    </header>
  );
}

import type { ReactNode } from "react";

import { cn } from "@/lib/utils";
import type { Attention } from "@/monitor/derive";
import type { FlightStatus, RequestStatus } from "@/monitor/types";

const STATUS_COLOR: Record<RequestStatus, string> = {
  open: "text-foreground",
  in_progress: "text-info",
  needs_clarification: "text-warning",
  closed: "text-status-closed",
};

/** Distinct shapes encode request status at a glance. */
export function StatusGlyph({
  status,
  attention = null,
  className,
}: {
  status: RequestStatus;
  attention?: Attention;
  className?: string;
}) {
  return (
    <svg
      viewBox="0 0 14 14"
      aria-hidden="true"
      className={cn("size-3.5 shrink-0", STATUS_COLOR[status], className)}
    >
      {status === "open" && <circle cx="6" cy="8" r="4.5" fill="currentColor" />}
      {status === "in_progress" && <path d="M6 2.5 11 8 6 13.5 1 8Z" fill="currentColor" />}
      {status === "needs_clarification" && <path d="M6 3 11 12.5H1Z" fill="currentColor" />}
      {status === "closed" && (
        <rect
          x="2"
          y="4"
          width="8"
          height="8"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
        />
      )}
      {attention && (
        <circle
          cx="11"
          cy="3"
          r="2.6"
          className={cn(
            attention === "returned" ? "fill-warning" : "fill-destructive",
            "stroke-card",
          )}
          strokeWidth="1"
        />
      )}
    </svg>
  );
}

export function statusTextClass(status: RequestStatus, attention: Attention): string {
  if (attention) return "text-destructive";
  return STATUS_COLOR[status];
}

export const FLIGHT_STATUS_COLOR: Record<FlightStatus, string> = {
  approved: "text-muted-foreground",
  in_flight: "text-info",
  delivered: "text-foreground",
  returned: "text-muted-foreground",
  overdue: "text-destructive",
  lost: "text-destructive",
};

/** One style for every clickable word inside text: bold, underlined, focus ring. */
export const linkClass =
  "cursor-pointer rounded-[2px] font-semibold text-foreground underline decoration-foreground/40 underline-offset-2 hover:decoration-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

export function PanelHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex min-h-12 shrink-0 items-center justify-between gap-2 border-b border-border px-4">
      <h2 className="font-display truncate text-[17px] font-bold tracking-tight">{title}</h2>
      {children}
    </div>
  );
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return <h3 className="mb-1.5 text-sm font-semibold text-foreground">{children}</h3>;
}

/** Marks a request on hold (hold_request); the reason is the tooltip and the screen reader text. */
export function HeldBadge({ reason, className }: { reason: string | null; className?: string }) {
  return (
    <span
      title={reason ?? "On hold"}
      className={cn(
        "shrink-0 rounded-[3px] border border-warning px-1 text-[10px] font-semibold tracking-[0.04em] text-warning uppercase",
        className,
      )}
    >
      Held<span className="sr-only">{reason ? `: ${reason}` : ""}</span>
    </span>
  );
}

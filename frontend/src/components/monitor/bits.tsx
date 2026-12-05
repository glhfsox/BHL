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

/** Shape and colour both encode the status; a text label always sits beside it. */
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
        <circle cx="11" cy="3" r="2.6" className="fill-destructive stroke-card" strokeWidth="1" />
      )}
    </svg>
  );
}

export function statusTextClass(status: RequestStatus, attention: Attention): string {
  if (attention) return "text-destructive";
  return STATUS_COLOR[status];
}

export const FLIGHT_STATUS_COLOR: Record<FlightStatus, string> = {
  in_flight: "text-info",
  delivered: "text-foreground",
  overdue: "text-destructive",
  lost: "text-destructive",
};

export function Tag({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "neutral" | "warning" | "danger";
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-5 shrink-0 items-center rounded-[2px] border px-1.5 text-[11px] font-medium whitespace-nowrap",
        tone === "neutral" && "border-border text-muted-foreground",
        tone === "warning" && "border-warning/50 text-warning",
        tone === "danger" && "border-destructive/50 text-destructive",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function PanelHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex min-h-[34px] shrink-0 items-center justify-between gap-2 border-b border-border px-3">
      <h2 className="truncate text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
        {title}
      </h2>
      {children}
    </div>
  );
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return (
    <h3 className="mb-1.5 text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
      {children}
    </h3>
  );
}

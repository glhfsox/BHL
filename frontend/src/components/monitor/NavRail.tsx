import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  FileText,
  ListOrdered,
  Map as MapIcon,
  Plane,
  Wrench,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { scrollToSection } from "@/lib/scroll";
import { formatDateTime } from "@/monitor/derive";
import type { DemoState } from "@/monitor/source";
import type { SnapshotResult } from "@/monitor/types";

export const SECTIONS: { id: string; label: string; icon: LucideIcon }[] = [
  { id: "map", label: "Map", icon: MapIcon },
  { id: "queue", label: "Queue", icon: ListOrdered },
  { id: "details", label: "Details", icon: FileText },
  { id: "records", label: "Records", icon: Plane },
];

const STATES: { value: DemoState; label: string }[] = [
  { value: "fresh", label: "Fresh" },
  { value: "stale", label: "Stale" },
];

// Highlights the section that crosses the middle band of the viewport.
function useActiveSection(): string {
  const [active, setActive] = useState("map");
  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) if (entry.isIntersecting) setActive(entry.target.id);
      },
      { rootMargin: "-40% 0px -55% 0px" },
    );
    for (const section of SECTIONS) {
      const element = document.getElementById(section.id);
      if (element) observer.observe(element);
    }
    return () => observer.disconnect();
  }, []);
  return active;
}

/** Left rail on desktop, sticky top bar on narrow screens: brand, sections, demo state. */
export function NavRail({
  result,
  demoState,
  onDemoState,
}: {
  result: SnapshotResult;
  demoState: DemoState;
  onDemoState: (state: DemoState) => void;
}) {
  const active = useActiveSection();
  return (
    <aside className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 bg-primary px-3 text-primary-foreground lg:h-dvh lg:w-24 lg:flex-col lg:items-stretch lg:gap-0 lg:px-0 lg:py-4">
      <div className="font-display flex items-center gap-2 text-lg font-bold tracking-tight lg:flex-col lg:gap-1 lg:pb-5 lg:text-sm">
        <img src="/eleos.png" width={32} height={32} alt="" className="shrink-0" />
        <span className="hidden min-[420px]:inline lg:inline">ELEOS</span>
      </div>

      <nav aria-label="Sections" className="ml-auto flex lg:ml-0 lg:flex-col lg:gap-1">
        {SECTIONS.map(({ id, label, icon: Icon }) => {
          const current = active === id;
          return (
            <a
              key={id}
              href={`#${id}`}
              aria-current={current ? "true" : undefined}
              onClick={(event) => {
                event.preventDefault();
                scrollToSection(id);
              }}
              className={cn(
                "relative flex size-11 flex-col items-center justify-center gap-1 rounded-sm text-xs focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary-foreground lg:mx-2 lg:h-16 lg:w-auto",
                current
                  ? "bg-primary-foreground/15 font-bold"
                  : "font-medium text-primary-foreground/75 hover:bg-primary-foreground/10 hover:text-primary-foreground",
              )}
            >
              {current && (
                <span
                  aria-hidden="true"
                  className="absolute inset-x-2 bottom-0 h-1 rounded-full bg-primary-foreground lg:inset-x-auto lg:inset-y-3 lg:-left-2 lg:h-auto lg:w-1"
                />
              )}
              <Icon aria-hidden="true" className="size-5" />
              <span className="hidden lg:inline">{label}</span>
              <span className="sr-only lg:hidden">{label}</span>
            </a>
          );
        })}
        <Link
          to="/dev"
          className="relative flex size-11 flex-col items-center justify-center gap-1 rounded-sm text-xs font-medium text-primary-foreground/75 hover:bg-primary-foreground/10 hover:text-primary-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary-foreground lg:mx-2 lg:h-16 lg:w-auto"
        >
          <Wrench aria-hidden="true" className="size-5" />
          <span className="hidden lg:inline">Dev</span>
          <span className="sr-only lg:hidden">Dev tools</span>
        </Link>
      </nav>

      <div className="hidden lg:mt-auto lg:flex lg:flex-col lg:items-center lg:gap-2 lg:px-2">
        <time
          dateTime={result.snapshot.takenAt}
          className="text-center text-xs leading-tight text-primary-foreground/75"
        >
          {formatDateTime(result.snapshot.takenAt)}
        </time>
        <div
          role="group"
          aria-label="Demo state"
          className="flex w-full flex-col gap-0.5 rounded-sm border border-primary-foreground/40 p-0.5"
        >
          <span className="text-center text-xs text-primary-foreground/75">Demo</span>
          {STATES.map((state) => (
            <button
              key={state.value}
              type="button"
              aria-pressed={demoState === state.value}
              onClick={() => onDemoState(state.value)}
              className={cn(
                "h-8 rounded-sm text-xs focus-visible:outline-primary-foreground",
                demoState === state.value
                  ? "bg-primary-foreground font-semibold text-primary focus-visible:outline-primary"
                  : "hover:bg-primary-foreground/15",
              )}
            >
              {state.label}
            </button>
          ))}
        </div>
      </div>
    </aside>
  );
}

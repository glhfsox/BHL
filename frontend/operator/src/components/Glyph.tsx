import type { RequestState } from "../lib/types";

export const GLYPH: Record<RequestState, string> = {
  open: "●",
  in_progress: "◆",
  needs_clarification: "▲",
  closed: "□",
};

export const STATE_LABEL: Record<RequestState, string> = {
  open: "Open",
  in_progress: "In progress",
  needs_clarification: "Needs clarification",
  closed: "Closed",
};

export function Glyph({ state }: { state: RequestState }) {
  return (
    <span className={`glyph glyph-${state}`} aria-hidden="true">
      {GLYPH[state]}
    </span>
  );
}

export function HeldTag() {
  return <span className="held">HELD</span>;
}

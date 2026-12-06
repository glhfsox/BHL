import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import { SPOOL_REACH } from "../lib/queue";
import type { Request } from "../lib/types";
import { Glyph, STATE_LABEL } from "./Glyph";

// Local grid: x east, y north, km from our post at (0, 0). The stage is a square of ±HALF km.
const PX_PER_KM = 48;
const HALF_KM = 20; // wide enough that panning never shows the edge
const SIZE = 2 * HALF_KM * PX_PER_KM;
const px = (x: number) => (x + HALF_KM) * PX_PER_KM;
const py = (y: number) => (HALF_KM - y) * PX_PER_KM;
const ZOOM_MIN = 0.5;
const ZOOM_MAX = 2;
const DRAG_THRESHOLD = 4;

interface Props {
  requests: Request[];
  landmarks: { name: string; x: number; y: number }[];
  selected?: Request;
  onSelect: (id: string) => void;
}

export function MapView({ requests, landmarks, selected, onSelect }: Props) {
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ x: number; y: number; panX: number; panY: number; moved: boolean } | null>(null);
  const justDragged = useRef(false);
  const box = useRef<HTMLDivElement>(null);

  // The point at the centre of the view: the selected request, else the post. Pan is an offset from it.
  const focus = selected?.place ? { x: px(selected.place.x), y: py(selected.place.y) } : { x: px(0), y: py(0) };
  const selectedId = selected?.id;
  useEffect(() => setPan({ x: 0, y: 0 }), [selectedId]);

  // Wheel zoom needs a non-passive listener to keep the page from scrolling.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      setZoom((z) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z * (e.deltaY < 0 ? 1.1 : 1 / 1.1))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const onPointerDown = (e: ReactPointerEvent) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest(".map-controls")) return;
    drag.current = { x: e.clientX, y: e.clientY, panX: pan.x, panY: pan.y, moved: false };
  };
  const onPointerMove = (e: ReactPointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.abs(dx) + Math.abs(dy) < DRAG_THRESHOLD) return;
    if (!d.moved) {
      d.moved = true;
      setDragging(true);
      box.current?.setPointerCapture?.(e.pointerId);
    }
    setPan({ x: d.panX + dx / zoom, y: d.panY + dy / zoom });
  };
  const endDrag = () => {
    if (drag.current?.moved) {
      justDragged.current = true;
      setTimeout(() => (justDragged.current = false), 0);
    }
    drag.current = null;
    setDragging(false);
  };

  const placed = requests.filter((r) => r.place);
  const flights = requests.filter((r) => r.place && r.flights.some((f) => f.status === "In flight" || f.status === "Overdue"));

  return (
    <div
      ref={box}
      className={`map ${dragging ? "map-dragging" : ""}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onClickCapture={(e) => {
        if (justDragged.current) e.stopPropagation();
      }}
      aria-label="Map. Drag to move, scroll to zoom."
    >
      <div
        className="map-stage"
        style={{
          width: SIZE,
          height: SIZE,
          left: `calc(50% + ${pan.x - focus.x}px)`, // pan is in map px; zoom scales around the view centre
          top: `calc(50% + ${pan.y - focus.y}px)`,
          transform: `scale(${zoom})`,
          transformOrigin: `${focus.x - pan.x}px ${focus.y - pan.y}px`,
        }}
      >
        <div className="map-grid" style={{ backgroundSize: `${PX_PER_KM}px ${PX_PER_KM}px` }} />
        <svg width={SIZE} height={SIZE} className="map-svg" aria-hidden="true">
          {SPOOL_REACH.map((s) => (
            <g key={s.spoolKm}>
              <circle className="reach" cx={px(0)} cy={py(0)} r={s.spoolKm * PX_PER_KM} />
              <text className="reach-label" x={px(0) + 8} y={py(s.spoolKm) - 6}>
                {s.spoolKm} km spool
              </text>
            </g>
          ))}
          {flights.map((r) => (
            <line
              key={r.id}
              className={r.attention === "overdue" ? "flight flight-overdue" : "flight"}
              x1={px(0)}
              y1={py(0)}
              x2={px(r.place!.x)}
              y2={py(r.place!.y)}
            />
          ))}
        </svg>
        {Array.from({ length: 19 }, (_, i) => (i - 9) * 2)
          .filter((k) => k !== 0)
          .flatMap((k) => [
            <span key={`x${k}`} className="tick" style={{ left: px(k) - 6, top: py(0) + 4 }}>{k}</span>,
            <span key={`y${k}`} className="tick" style={{ left: px(0) + 5, top: py(k) - 7 }}>{k}</span>,
          ])}
        {landmarks.map((l) => (
          <span key={l.name} className="landmark" style={{ left: px(l.x) - 30, top: py(l.y) - 30 }}>{l.name}</span>
        ))}
        <div className="post" style={{ left: px(0) - 9, top: py(0) - 9 }} />
        <span className="post-label" style={{ left: px(0) + 14, top: py(0) - 8 }}>Post</span>
        {placed.map((r) => {
          const isSel = r.id === selectedId;
          return (
            <button
              key={r.id}
              type="button"
              className={`pin ${isSel ? "pin-selected" : ""} ${selected && !isSel ? "pin-dim" : ""} ${r.state === "closed" ? "pin-closed" : ""}`}
              style={{ left: px(r.place!.x) - 15, top: py(r.place!.y) - 15 }}
              onClick={() => onSelect(r.id)}
              aria-label={`${r.id} ${r.sender}, ${STATE_LABEL[r.state]}`}
            >
              <span className="pin-mark">
                <Glyph state={r.state} />
                {r.attention && <span className="attn" />}
              </span>
              <span className="pin-label">{r.id}</span>
            </button>
          );
        })}
      </div>

      <div className="map-controls">
        <button type="button" onClick={() => { setPan({ x: 0, y: 0 }); setZoom(1); }}>Re-centre</button>
        <button type="button" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(ZOOM_MAX, z * 1.25))}>+</button>
        <button type="button" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(ZOOM_MIN, z / 1.25))}>−</button>
      </div>

      <div className="legend map-controls">
        <span><Glyph state="open" /></span><span>Open</span>
        <span><Glyph state="in_progress" /></span><span>In progress</span>
        <span><Glyph state="needs_clarification" /></span><span>Needs clarification</span>
        <span><Glyph state="closed" /></span><span className="muted">Closed</span>
        <span className="legend-dot" /><span>Flight overdue or lost</span>
        <span className="legend-line" /><span>Flight in the air</span>
        <span className="legend-ring" /><span>Spool length</span>
      </div>
    </div>
  );
}

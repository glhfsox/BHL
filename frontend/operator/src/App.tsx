import { useMemo, useState } from "react";
import { AgentPanel } from "./components/AgentPanel";
import { Drones } from "./components/Drones";
import { Details } from "./components/Details";
import { MapView } from "./components/MapView";
import { Messages } from "./components/Messages";
import { Queue } from "./components/Queue";
import { INBOX_SUMMARY, LANDMARKS } from "./lib/demo";
import { useSnapshot } from "./lib/useSnapshot";
import { rankQueue } from "./lib/queue";
import type { QueueFilter } from "./lib/queue";
import type { Request } from "./lib/types";

function hhmm(iso: string): string {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "" : `${d.toISOString().slice(11, 16)} UTC`;
}

export function App({ requests: override }: { requests?: Request[] }) {
  const { snapshot, stale, refresh } = useSnapshot();
  const requests = override ?? snapshot.requests;
  const liveText = stale ? "Stale since" : snapshot.source === "store" ? "Live · store" : "Demo data";
  const [selectedId, setSelectedId] = useState<string | undefined>("R-12");
  const [filter, setFilter] = useState<QueueFilter>("all");
  const ranked = useMemo(() => rankQueue(requests), [requests]);
  const selected = requests.find((r) => r.id === selectedId);
  const rankOf = (id: string) => ranked.find((x) => x.request.id === id)?.rank;
  const active = ranked.map((x) => x.request);
  const unplaced = ranked.filter((x) => !x.request.place);

  const select = (id: string) => {
    setSelectedId(id);
    document.getElementById("map")?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };
  const counters: { label: string; n: number; filter: QueueFilter; glyph?: string }[] = [
    { glyph: "▲", label: "need clarification", n: active.filter((r) => r.state === "needs_clarification").length, filter: "attention" },
    { glyph: "•", label: "overdue or lost", n: active.filter((r) => r.attention).length, filter: "attention" },
    { label: "held", n: active.filter((r) => r.held).length, filter: "held" },
    { label: "without location", n: unplaced.length, filter: "no_place" },
  ];

  return (
    <div className="shell">
      <main className="main">
        <header className="topbar">
          <span className="brand">ELEOS</span>
          <span className="eyebrow">NEEDS ATTENTION</span>
          {counters.map((c) => (
            <a key={c.label} href="#queue" className={c.n ? "counter" : "counter counter-zero"} onClick={() => setFilter(c.filter)}>
              {c.glyph && <span aria-hidden="true">{c.glyph} </span>}<b>{c.n}</b> {c.label}
            </a>
          ))}
          <span className="push-right muted live"><span className="live-dot" />{liveText} <b className="now">{hhmm(snapshot.takenAt)}</b></span>
        </header>

        <section id="map" className="map-row" aria-label="Map and details">
          <div className="map-wrap">
            <MapView requests={requests} landmarks={LANDMARKS} selected={selected} onSelect={select} />
            {unplaced.length > 0 && (
              <div className="unplaced">
                <b>{unplaced.length} without location:</b>
                {unplaced.map(({ request: r }) => (
                  <button key={r.id} type="button" className={`chip ${r.id === selectedId ? "chip-active" : ""}`} onClick={() => select(r.id)}>
                    ▲ {r.id} {r.sender}
                  </button>
                ))}
              </div>
            )}
          </div>
          {selected && <Details key={selected.id} request={selected} rank={rankOf(selected.id)} snapshot={snapshot} requests={requests} stale={stale} onDone={refresh} onClose={() => setSelectedId(undefined)} />}
        </section>

        <AgentPanel snapshot={snapshot} stale={stale} onSelect={select} onDone={refresh} />
        <Drones drones={snapshot.drones} stale={stale} demo={snapshot.source === "demo"} onDone={refresh} />
        <Queue ranked={ranked} filter={filter} onFilter={setFilter} selectedId={selectedId} onSelect={select} />
        <Messages summary={INBOX_SUMMARY} messages={snapshot.inbox} onSelect={select} failedInbox={snapshot.failedInbox} requests={requests} catalog={snapshot.catalog} stale={stale} demo={snapshot.source === "demo"} onDone={refresh} />
      </main>
    </div>
  );
}

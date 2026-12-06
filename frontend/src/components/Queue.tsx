import { FILTERS, stillNeededText } from "../lib/queue";
import type { QueueFilter, Ranked } from "../lib/queue";
import { Glyph, HeldTag } from "./Glyph";

interface Props {
  ranked: Ranked[];
  filter: QueueFilter;
  onFilter: (f: QueueFilter) => void;
  selectedId?: string;
  onSelect: (id: string) => void;
}

export function Queue({ ranked, filter, onFilter, selectedId, onSelect }: Props) {
  const test = FILTERS.find((f) => f.key === filter)!.test;
  return (
    <section id="queue" className="card" aria-label="Priority queue">
      <div className="card-head">
        <h2>Priority queue</h2>
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            className={`chip ${f.key === filter ? "chip-on" : ""}`}
            aria-pressed={f.key === filter}
            onClick={() => onFilter(f.key)}
          >
            {f.label} {ranked.filter((x) => f.test(x.request)).length}
          </button>
        ))}
        <span className="small muted push-right">Most urgent first: urgency, wounded, waiting time</span>
      </div>
      <div className="scroll-x">
        <table className="table queue">
          <thead>
            <tr><th>#</th><th>Request</th><th>Sender</th><th>Still needed</th><th>Place</th><th className="num">Waiting</th><th>Status</th></tr>
          </thead>
          <tbody>
            {ranked
              .filter((x) => test(x.request))
              .map(({ request: r, rank }) => (
                <tr key={r.id} className={r.id === selectedId ? "row-selected" : undefined}>
                  <td className="muted">{rank}</td>
                  <td>
                    <button type="button" className="row-link" onClick={() => onSelect(r.id)}>
                      <Glyph state={r.state} /> {r.id}
                    </button>
                    {r.held && <> <HeldTag /></>}
                  </td>
                  <td>{r.sender}</td>
                  <td>{stillNeededText(r)}</td>
                  <td className={r.place ? undefined : "muted"}>{r.place ? r.place.said : "no place yet"}</td>
                  <td className="num">{r.waitingMin}m</td>
                  <td className={r.attention || r.held ? "strong" : undefined}>{r.status}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

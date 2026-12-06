import { useState } from "react";
import type { ReactNode } from "react";
import { agent } from "../lib/api";
import { replyText } from "./AgentPanel";
import { inFlightText, quantity, stillNeededText } from "../lib/queue";
import type { Snapshot } from "../lib/api";
import type { Request } from "../lib/types";
import { ProposalCard } from "./ProposalCard";
import { RequestEdit } from "./RequestEdit";
import { FlightReport } from "./FlightReport";
import { Glyph, HeldTag, STATE_LABEL } from "./Glyph";

function Collapsible({ title, children }: { title: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="d-section d-collapsible">
      <button type="button" className="d-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "▼" : "▶"} {title}
      </button>
      {open && <div className="d-collapsible-body">{children}</div>}
    </div>
  );
}

function statusNote(r: Request): string {
  if (r.state === "closed") return "Everything delivered.";
  if (r.held) return "Held: the agent proposes nothing here until the operator releases it.";
  if (r.state === "needs_clarification") return "Waiting for the sender’s answer before anything can fly.";
  const out = r.flights.filter((f) => f.status === "In flight" || f.status === "Overdue").length;
  if (out) return `${out} flight${out > 1 ? "s" : ""} approved or in the air for the outstanding quantity.`;
  return "Waiting for a flight.";
}

export function Details({
  request: r,
  rank,
  snapshot,
  requests,
  stale,
  onDone,
  onClose,
}: {
  request: Request;
  rank?: number;
  snapshot: Snapshot;
  requests: Request[];
  stale: boolean;
  onDone: () => void;
  onClose: () => void;
}) {
  const proposals = snapshot.proposals.filter((p) => p.requestId === r.id);
  const [flightId, setFlightId] = useState<string>();
  const flight = r.flights.find((f) => f.id === flightId);
  const demo = snapshot.source === "demo";
  const [holdOpen, setHoldOpen] = useState(false);
  const [holdReason, setHoldReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string }>();
  const run = async (cmd: Parameters<typeof agent>[0]) => {
    setBusy(true);
    setMsg(undefined);
    const res = await agent(cmd);
    setMsg(replyText(res));
    setBusy(false);
    if (res.ok) {
      setHoldOpen(false);
      setHoldReason("");
      onDone();
    }
  };
  const off = stale || demo || busy;
  const head = (
    <div className="d-head">
      <h2>{flight ? "Flight report" : "Details"}</h2>
      <button type="button" className="icon-button" aria-label="Close details" onClick={onClose}>×</button>
    </div>
  );
  if (flight) {
    return (
      <aside className="details" aria-label="Details">
        {head}
        <FlightReport flight={flight} request={r} onBack={() => setFlightId(undefined)} stale={stale} demo={snapshot.source === "demo"} onDone={onDone} />
      </aside>
    );
  }
  return (
    <aside className="details" aria-label="Details">
      {head}

      <div className="d-section">
        <div className="d-title">{r.id} / {r.sender}</div>
        <div className="d-state">
          <Glyph state={r.state} /> {STATE_LABEL[r.state]}
          {r.held && <> · <HeldTag /> <span className="muted">{r.held}</span></>}
        </div>
        <div className="muted">Received {r.received} &nbsp; {r.place ? r.place.said : "no place yet"}</div>
        {rank !== undefined && <div className="muted">#{rank} in the queue</div>}
      </div>

      {proposals.map((p) => (
        <ProposalCard key={p.id} proposal={p} catalog={snapshot.catalog} drones={snapshot.drones} spoolTypes={snapshot.spoolTypes} stale={stale} onDone={onDone} />
      ))}
      {snapshot.source === "demo" && proposals.length === 0 && r.proposal && (
        <div className="d-section">
          <h3>Agent proposal</h3>
          <div>Send <b>{r.proposal}</b></div>
          <div className="muted">All 7 checks pass · weight, battery, fiber, stock, need, drone, request</div>
        </div>
      )}

      {r.state !== "closed" && (
        <div className="d-section">
          {r.held ? (
            <button type="button" className="secondary" disabled={off} onClick={() => run({ command: "release", request_id: r.id })}>Release</button>
          ) : (
            <>
              <button type="button" className="secondary" disabled={off} onClick={() => setHoldOpen(!holdOpen)}>Hold…</button>
              {holdOpen && (
                <div className="ap-form">
                  <label>Reason
                    <input value={holdReason} onChange={(e) => setHoldReason(e.target.value)} />
                  </label>
                  <button type="button" className="primary" disabled={off || !holdReason.trim()} onClick={() => run({ command: "hold", request_id: r.id, reason_text: holdReason.trim() })}>Hold request</button>
                </div>
              )}
            </>
          )}
          {msg && <p className={msg.ok ? "ap-info" : "ap-error"} role={msg.ok ? "status" : "alert"}>{msg.text}</p>}
        </div>
      )}

      <RequestEdit request={r} requests={requests} catalog={snapshot.catalog} disabled={stale || snapshot.source === "demo"} onDone={onDone} />

      <div className="d-section">
        <h3>Delivery status</h3>
        <dl className="d-pairs">
          <dt>Still needed</dt><dd>{stillNeededText(r)}</dd>
          <dt>In flight</dt><dd>{inFlightText(r)}</dd>
        </dl>
        <p className="muted">{statusNote(r)}</p>
        {r.flights.map((f) => (
          <div key={f.id} className="flight-card">
            <b className="underline">{f.id}</b>
            <span>{f.status}</span>
            <span className="muted">{f.what}</span>
            <button type="button" className="link" onClick={() => setFlightId(f.id)}>View report</button>
          </div>
        ))}
      </div>

      <Collapsible title="Radio message">
        {r.messages.map((m) => (
          <div key={m.time} className="d-message">
            <div className="small muted">{m.time} · {m.note}</div>
            <div>“{m.text}”</div>
          </div>
        ))}
      </Collapsible>

      <Collapsible title="Extracted fields">
        <dl className="d-pairs">
          {r.extracted.map((x) => (
            <div key={x.field} className="d-pair">
              <dt>{x.field}</dt>
              <dd><b>{x.value}</b> <span className="muted">from “{x.quote}”</span></dd>
            </div>
          ))}
        </dl>
      </Collapsible>

      <div className="d-section">
        <h3>Supplies</h3>
        <table className="table">
          <thead>
            <tr><th>Item</th><th className="num">Requested</th><th className="num">Delivered</th><th className="num">In flight</th><th className="num">Still needed</th></tr>
          </thead>
          <tbody>
            {r.needs.map((n) => (
              <tr key={n.item}>
                <td>{n.item}</td>
                <td className="num">{quantity(n.requested, n)}</td>
                <td className="num">{quantity(n.delivered, n)}</td>
                <td className="num">{quantity(n.inFlight, n)}</td>
                <td className="num">{quantity(n.stillNeeded, n)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {r.unclear.map((q) => (
          <p key={q} className="muted">▲ {q}</p>
        ))}
      </div>

      <Collapsible title="History">
        {r.history.map((h, i) => (
          <div key={i} className="d-history">
            <span>{h.time}</span><span className="muted">{h.source}</span><span>{h.what}</span>
          </div>
        ))}
      </Collapsible>
    </aside>
  );
}

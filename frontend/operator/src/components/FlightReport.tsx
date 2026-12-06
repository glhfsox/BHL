import type { FlightCard, Request } from "../lib/types";

const LOSS_LIMIT = 2; // data/kb/operations.md, loss_limit

function outcome(f: FlightCard): string {
  switch (f.status) {
    case "Delivered":
      return "Delivered";
    case "Lost":
      return f.cause ? `Lost · ${f.cause}` : "Lost";
    case "Returned":
      return "Returned · not delivered";
    case "Overdue":
      return "Overdue · outcome not reported yet";
    default:
      return "In the air";
  }
}

export function FlightReport({ flight: f, request: r, onBack }: { flight: FlightCard; request: Request; onBack: () => void }) {
  const losses = r.flights.filter((x) => x.status === "Lost").length;
  return (
    <>
      <div className="d-section">
        <button type="button" className="link" onClick={onBack}>← {r.id} / {r.sender}</button>
        <div className="d-title" style={{ marginTop: 8 }}>Flight {f.id}</div>
        <div className="d-state">{outcome(f)}</div>
        {f.reportedBy && <div className="muted">Reported by the {f.reportedBy}</div>}
      </div>

      {f.status === "Overdue" && (
        <div className="d-section">
          <h3>Report the outcome</h3>
          <p className="muted">The flight took longer than twice its expected time. Confirm what happened.</p>
          <div className="d-actions">
            <button type="button" className="secondary" disabled>Delivered</button>
            <button type="button" className="secondary" disabled>Lost…</button>
            <button type="button" className="secondary" disabled>Returned</button>
          </div>
          <p className="small muted">Not connected yet: will go through agent.cli (#78), the same path as /outcome in the IDE chat.</p>
        </div>
      )}

      <div className="d-section">
        <h3>Flight</h3>
        <dl className="d-pairs d-pairs-plain">
          <dt>Drone</dt><dd>{f.drone}</dd>
          <dt>Spool</dt><dd>{f.spool}</dd>
          <dt>Cargo</dt><dd>{f.cargo}</dd>
          <dt>Approved</dt><dd>{f.approved}</dd>
          <dt>Due</dt><dd>{f.due}</dd>
          <dt>Ended</dt><dd>{f.ended ?? "—"}</dd>
        </dl>
      </div>

      {f.status === "Lost" && (
        <div className="d-section">
          <h3>Losses to this place</h3>
          <div><b>{losses} of {LOSS_LIMIT}</b> {losses >= LOSS_LIMIT ? "· limit reached: the agent holds the request until the operator releases it" : "· the agent can still propose a retry"}</div>
        </div>
      )}

      <div className="d-section">
        <h3>History</h3>
        {f.history.map((h, i) => (
          <div key={i} className="d-history">
            <span>{h.time}</span><span className="muted">{h.source}</span><span>{h.what}</span>
          </div>
        ))}
      </div>
    </>
  );
}

import { useState } from "react";
import { agent } from "../lib/api";
import type { FlightCard, Request } from "../lib/types";
import { replyText } from "./AgentPanel";

const CAUSES = ["fiber_break", "shot_down", "battery", "other"];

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

export function FlightReport({
  flight: f,
  request: r,
  onBack,
  stale = false,
  demo = false,
  onDone = () => {},
}: {
  flight: FlightCard;
  request: Request;
  onBack: () => void;
  stale?: boolean;
  demo?: boolean;
  onDone?: () => void;
}) {
  const [lostOpen, setLostOpen] = useState(false);
  const [cause, setCause] = useState(CAUSES[0]);
  const [other, setOther] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string }>();
  const off = stale || demo || busy;
  const send = async (outcome: "delivered" | "lost" | "returned", c?: string) => {
    setBusy(true);
    setMsg(undefined);
    const res = await agent({ command: "outcome", flight_id: f.id, outcome, ...(c ? { cause: c } : {}) });
    setMsg(replyText(res));
    setBusy(false);
    if (res.ok) onDone();
  };
  const lostCause = cause === "other" ? other.trim() : cause;
  const losses = r.flights.filter((x) => x.status === "Lost").length;
  return (
    <>
      <div className="d-section">
        <button type="button" className="link" onClick={onBack}>← {r.id} / {r.sender}</button>
        <div className="d-title" style={{ marginTop: 8 }}>Flight {f.id}</div>
        <div className="d-state">{outcome(f)}</div>
        {f.reportedBy && <div className="muted">Reported by the {f.reportedBy}</div>}
      </div>

      {(f.status === "Overdue" || f.status === "In flight") && (
        <div className="d-section">
          <h3>Report the outcome</h3>
          <p className="muted">{f.status === "Overdue" ? "The flight took longer than twice its expected time. Confirm what happened." : "Report it only when you know the outcome."}</p>
          <div className="d-actions">
            <button type="button" className="secondary" disabled={off} onClick={() => send("delivered")}>Delivered</button>
            <button type="button" className="secondary" disabled={off} onClick={() => setLostOpen(!lostOpen)}>Lost…</button>
            <button type="button" className="secondary" disabled={off} onClick={() => send("returned")}>Returned</button>
          </div>
          {lostOpen && (
            <div className="ap-form">
              <label>Cause
                <select value={cause} onChange={(e) => setCause(e.target.value)}>
                  {CAUSES.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              {cause === "other" && (
                <label>Cause text
                  <input value={other} onChange={(e) => setOther(e.target.value)} />
                </label>
              )}
              <button type="button" className="primary" disabled={off || !lostCause} onClick={() => send("lost", lostCause)}>Report lost</button>
            </div>
          )}
          {(stale || demo) && <p className="small muted">{demo ? "Demo data: not connected." : "Stale: reconnecting."}</p>}
          {msg && <p className={msg.ok ? "ap-info" : "ap-error"} role={msg.ok ? "status" : "alert"}>{msg.text}</p>}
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

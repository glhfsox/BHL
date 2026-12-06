import { useState } from "react";
import { agent } from "../lib/api";
import type { DroneRow } from "../lib/api";

interface Props {
  drones: DroneRow[];
  stale: boolean;
  demo: boolean;
  onDone: () => void;
}

/** Drone list with a ready <-> maintenance toggle (/drone). In-flight drones have no button. */
export function Drones({ drones, stale, demo, onDone }: Props) {
  const [asking, setAsking] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState("");
  const [error, setError] = useState("");
  const disabled = stale || demo || busy;

  async function set(id: string, status: "ready" | "maintenance", why?: string) {
    setBusy(true);
    setInfo("");
    setError("");
    const r = await agent({ command: "drone", drone_id: id, status, ...(why ? { reason: why } : {}) });
    setBusy(false);
    if (r.ok === false || r.error) {
      setError(`${r.error ?? "error"}${r.message ? `: ${r.message}` : ""}`);
      return;
    }
    setInfo(r.text ?? `${id} is now ${status}`);
    setAsking(null);
    setReason("");
    onDone();
  }

  return (
    <section className="drones" aria-label="Drones">
      <h3>Drones</h3>
      {drones.length === 0 && <p className="muted">No drones.</p>}
      <ul>
        {drones.map((d) => (
          <li key={d.id}>
            <b>{d.id}</b> <span className="muted">{d.status}</span>
            {d.status === "ready" && asking !== d.id && (
              <button type="button" className="secondary small-button" disabled={disabled} onClick={() => { setAsking(d.id); setError(""); }}>Take out…</button>
            )}
            {d.status === "maintenance" && (
              <button type="button" className="secondary small-button" disabled={disabled} onClick={() => set(d.id, "ready")}>Bring back</button>
            )}
            {asking === d.id && (
              <span className="dr-ask">
                <input aria-label="Reason" placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
                <button type="button" className="small-button" disabled={disabled} onClick={() => set(d.id, "maintenance", reason.trim() || undefined)}>Confirm</button>
                <button type="button" className="secondary small-button" onClick={() => setAsking(null)}>Cancel</button>
              </span>
            )}
          </li>
        ))}
      </ul>
      {info && <p className="dr-info" role="status">{info}</p>}
      {error && <p className="dr-error" role="alert">{error}</p>}
    </section>
  );
}

import { useState } from "react";
import { decide } from "../lib/api";
import type { CatalogItem, Decision, DroneRow, OpenProposal, ProposalChanges, SpoolTypeRow, StoreReply } from "../lib/api";

interface Props {
  proposal: OpenProposal;
  catalog: CatalogItem[];
  drones: DroneRow[];
  spoolTypes: SpoolTypeRow[];
  stale: boolean;
  onDone: () => void;
}

const REASONS: { value: Exclude<Decision, "approve">; label: string }[] = [
  { value: "skip", label: "Skip for now" },
  { value: "drone_unavailable", label: "Drone unavailable" },
  { value: "hold", label: "Hold the request" },
  { value: "other", label: "Other (text required)" },
];

export function ProposalCard({ proposal: p, catalog, drones, spoolTypes, stale, onDone }: Props) {
  const nameOf = (sku: string) => catalog.find((c) => c.sku === sku)?.name ?? sku;
  const unitOf = (sku: string) => catalog.find((c) => c.sku === sku)?.unit ?? "";
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const [droneId, setDroneId] = useState(p.droneId);
  const [spoolId, setSpoolId] = useState(p.spoolTypeId);
  const [qty, setQty] = useState<Record<string, number>>({ ...p.items });
  const [addSku, setAddSku] = useState("");
  const [reason, setReason] = useState<Exclude<Decision, "approve">>("skip");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [edited, setEdited] = useState(false);

  const disabled = busy || stale;

  function changes(): ProposalChanges {
    const c: ProposalChanges = {};
    if (droneId !== p.droneId) c.drone_id = droneId;
    if (spoolId !== p.spoolTypeId) c.spool_type_id = spoolId;
    const items = Object.fromEntries(Object.entries(qty).filter(([, q]) => q > 0));
    const same =
      Object.keys(items).length === Object.keys(p.items).length &&
      Object.entries(items).every(([k, q]) => p.items[k] === q);
    if (!same) c.items = items;
    return c;
  }

  async function send(body: Parameters<typeof decide>[0]) {
    setBusy(true);
    setError(null);
    const r: StoreReply = await decide(body);
    setBusy(false);
    if (r.ok) {
      if (body.decision === "approve") {
        setInfo(`Approved: flight ${r.flight_id ?? "?"}${r.new_request_id ? ` + new request ${r.new_request_id}` : ""}`);
      } else if (r.unchanged) {
        setInfo(`Rejected, but: ${r.unchanged}`);
      } else {
        setInfo("Rejected");
      }
      onDone();
      return;
    }
    const msg = r.message ? `: ${r.message}` : "";
    if (r.error === "already_decided") {
      setError(`Decided elsewhere${msg}`);
      onDone();
    } else if (r.error === "store_unavailable") {
      setError("Store busy, try again");
    } else {
      setError(`${r.error ?? "error"}${msg}`);
    }
  }

  const addable = catalog.filter((c) => !(c.sku in qty));

  return (
    <div className="proposal-card" aria-label={`Proposal for ${p.requestId}`}>
      <h3>
        Agent proposal for {p.requestId} {edited && <span className="pc-edited">edited</span>}
      </h3>
      <div className="pc-grid">
        <div>Drone <b>{p.droneId}</b></div>
        <div>Spool <b>{p.spoolTypeId}</b></div>
        <div>Distance <b>{p.distanceKm} km</b></div>
        <div>Cargo <b>{p.cargoKg} kg</b></div>
        <div>Attempt <b>{p.attempt}</b></div>
      </div>
      <ul className="pc-load">
        {Object.entries(p.items).map(([sku, q]) => (
          <li key={sku}>{nameOf(sku)} × {q}</li>
        ))}
      </ul>
      <ul className="pc-checks">
        {p.checks.map((c) => (
          <li key={c.check} className={c.ok ? "pc-ok" : "pc-fail"}>
            {c.ok ? "✓" : "✗"} {c.check}: {c.detail}
          </li>
        ))}
      </ul>
      {p.card && (
        <details>
          <summary>Card text</summary>
          <pre className="pc-text">{p.card}</pre>
        </details>
      )}
      {p.split && <p className="pc-note">Approve sends the clear part; unclear items go to a new request.</p>}

      {mode === "edit" && (
        <div className="pc-form">
          <label>Drone
            <select value={droneId} onChange={(e) => setDroneId(e.target.value)}>
              {drones.map((d) => <option key={d.id} value={d.id}>{d.id} ({d.status})</option>)}
            </select>
          </label>
          <label>Spool type
            <select value={spoolId} onChange={(e) => setSpoolId(e.target.value)}>
              {spoolTypes.map((s) => <option key={s.id} value={s.id}>{s.id} ({s.lengthKm} km)</option>)}
            </select>
          </label>
          {Object.keys(qty).map((sku) => (
            <label key={sku}>{nameOf(sku)} {unitOf(sku)}
              <input type="number" min={0} aria-label={`Quantity ${sku}`} value={qty[sku]}
                onChange={(e) => setQty({ ...qty, [sku]: Math.max(0, Number(e.target.value)) })} />
            </label>
          ))}
          <label>Add item
            <select aria-label="Add item" value={addSku} onChange={(e) => { if (e.target.value) setQty({ ...qty, [e.target.value]: 1 }); setAddSku(""); }}>
              <option value="">…</option>
              {addable.map((c) => <option key={c.sku} value={c.sku}>{c.name}</option>)}
            </select>
          </label>
          <div className="pc-actions">
            <button className="primary small-button" disabled={disabled} onClick={() => {
              const c = changes();
              if (Object.keys(c).length === 0) { setError("Nothing changed"); return; }
              setEdited(true);
              void send({ proposal_id: p.id, decision: "approve", changes: c });
            }}>Approve edited</button>
            <button className="secondary small-button" disabled={busy} onClick={() => setMode("view")}>Cancel</button>
          </div>
        </div>
      )}

      {mode === "reject" && (
        <div className="pc-form">
          <label>Reason
            <select aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value as typeof reason)}>
              {REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </label>
          <label>Note
            <input aria-label="Reason text" value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <div className="pc-actions">
            <button className="primary small-button" disabled={disabled || (reason === "other" && !text.trim())} onClick={() =>
              void send({ proposal_id: p.id, decision: reason, ...(text.trim() ? { reason_text: text.trim() } : {}) })
            }>Confirm reject</button>
            <button className="secondary small-button" disabled={busy} onClick={() => setMode("view")}>Cancel</button>
          </div>
        </div>
      )}

      {mode === "view" && (
        <div className="pc-actions">
          <button className="primary" disabled={disabled} onClick={() => void send({ proposal_id: p.id, decision: "approve" })}>Approve</button>
          <button className="secondary" disabled={disabled} onClick={() => setMode("edit")}>Edit, then approve</button>
          <button className="secondary" disabled={disabled} onClick={() => setMode("reject")}>Reject…</button>
        </div>
      )}
      {stale && <p className="pc-note">Data is stale: reconnect before deciding.</p>}
      {error && <p className="pc-error" role="alert">{error}</p>}
      {info && <p className="pc-info" role="status">{info}</p>}
    </div>
  );
}

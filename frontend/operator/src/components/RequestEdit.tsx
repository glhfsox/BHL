import { useState } from "react";
import { editRequest } from "../lib/api";
import type { CatalogItem, EditRequestBody, StoreReply } from "../lib/api";
import type { Request } from "../lib/types";

interface Row {
  sku: string;
  quantity: string; // blank = unknown
}

type Changes = Extract<EditRequestBody, { action: "edit" }>["changes"];

export function RequestEdit({
  request: r,
  requests,
  catalog,
  disabled,
  onDone,
}: {
  request: Request;
  requests: Request[];
  catalog: CatalogItem[];
  disabled: boolean;
  onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [x, setX] = useState("");
  const [y, setY] = useState("");
  const [note, setNote] = useState("");
  const [casualties, setCasualties] = useState(String(r.casualties));
  const [reason, setReason] = useState("");
  const [into, setInto] = useState("");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  const initial = {
    items: r.needs.map((n) => ({ sku: n.sku ?? n.item, quantity: String(n.requested) })),
    x: r.place ? String(r.place.x) : "",
    y: r.place ? String(r.place.y) : "",
  };

  const start = () => {
    setRows(initial.items);
    setX(initial.x);
    setY(initial.y);
    setNote("");
    setCasualties(String(r.casualties));
    setReason("");
    setError(undefined);
    setOpen(true);
  };

  const send = async (body: EditRequestBody) => {
    setBusy(true);
    setError(undefined);
    const reply: StoreReply = await editRequest(body);
    setBusy(false);
    if (reply.ok) {
      setOpen(false);
      onDone();
    } else {
      setError(`${reply.error ?? "error"}: ${reply.message ?? "the store refused"}`);
    }
  };

  const submit = () => {
    const changes: Changes = {};
    const items = rows
      .filter((row) => row.sku)
      .map((row) => ({ sku: row.sku, quantity: row.quantity.trim() === "" ? null : Number(row.quantity) }));
    const same =
      rows.length === initial.items.length && rows.every((row, i) => row.sku === initial.items[i].sku && row.quantity === initial.items[i].quantity);
    if (!same) changes.items = items;
    if (x.trim() !== "" && y.trim() !== "" && (x !== initial.x || y !== initial.y || note.trim())) {
      changes.place = { x_km: Number(x), y_km: Number(y), ...(note.trim() ? { note: note.trim() } : {}) };
    }
    if (casualties.trim() !== "" && Number(casualties) !== r.casualties) changes.casualties = Number(casualties);
    if (Object.keys(changes).length === 0) {
      setError("nothing_changed: change at least one field");
      return;
    }
    void send({ action: "edit", request_id: r.id, changes, ...(reason.trim() ? { reason_text: reason.trim() } : {}) });
  };

  const others = requests.filter((o) => o.id !== r.id && o.state !== "closed");

  if (!open) {
    return (
      <div className="d-actions">
        <button type="button" className="secondary" disabled={disabled} onClick={start}>Edit request</button>
      </div>
    );
  }

  return (
    <form className="d-section req-edit" aria-label="Edit request" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <h3>Edit {r.id}</h3>
      <fieldset disabled={busy}>
        <legend>Items (replaces the whole list; blank quantity = unknown)</legend>
        {rows.map((row, i) => (
          <div key={i} className="re-row">
            <select aria-label={`Item ${i + 1}`} value={row.sku} onChange={(e) => setRows(rows.map((x2, j) => (j === i ? { ...x2, sku: e.target.value } : x2)))}>
              <option value="">Choose…</option>
              {catalog.map((c) => (
                <option key={c.sku} value={c.sku}>{c.name} ({c.unit})</option>
              ))}
              {row.sku && !catalog.some((c) => c.sku === row.sku) && <option value={row.sku}>{row.sku}</option>}
            </select>
            <input aria-label={`Quantity ${i + 1}`} type="number" min="0" value={row.quantity} onChange={(e) => setRows(rows.map((x2, j) => (j === i ? { ...x2, quantity: e.target.value } : x2)))} />
            <button type="button" className="link" onClick={() => setRows(rows.filter((_, j) => j !== i))}>Remove</button>
          </div>
        ))}
        <button type="button" className="link" onClick={() => setRows([...rows, { sku: "", quantity: "" }])}>+ Add item</button>
      </fieldset>
      <div className="re-row">
        <label>x km <input aria-label="x km" type="number" step="any" value={x} onChange={(e) => setX(e.target.value)} /></label>
        <label>y km <input aria-label="y km" type="number" step="any" value={y} onChange={(e) => setY(e.target.value)} /></label>
        <label>Note <input aria-label="Place note" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      </div>
      <label className="re-row">Casualties <input aria-label="Casualties" type="number" min="0" value={casualties} onChange={(e) => setCasualties(e.target.value)} /></label>
      <label className="re-col">Reason <input aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {error && <p className="re-error" role="alert">{error}</p>}
      <div className="d-actions">
        <button type="submit" className="primary" disabled={busy}>Save changes</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => setOpen(false)}>Close</button>
      </div>
      <div className="re-row">
        <select aria-label="Merge into" value={into} onChange={(e) => setInto(e.target.value)}>
          <option value="">Merge into…</option>
          {others.map((o) => (
            <option key={o.id} value={o.id}>{o.id} {o.sender}</option>
          ))}
        </select>
        <button type="button" className="secondary" disabled={busy || !into} onClick={() => void send({ action: "merge", request_id: r.id, into })}>Merge</button>
      </div>
      <div className="d-actions">
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={() => {
            if (!reason.trim()) setError("reason_required: enter a reason to cancel");
            else void send({ action: "cancel", request_id: r.id, reason_text: reason.trim() });
          }}
        >
          Cancel request
        </button>
      </div>
    </form>
  );
}

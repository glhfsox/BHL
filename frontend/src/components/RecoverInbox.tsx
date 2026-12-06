import { useState } from "react";
import type { FormEvent } from "react";
import { recoverInbox } from "../lib/api";
import type { CatalogItem, FailedInboxRow } from "../lib/api";
import type { Request } from "../lib/types";

interface Props {
  row: FailedInboxRow;
  requests: Request[];
  catalog: CatalogItem[];
  disabled: boolean;
  onDone: () => void;
  onClose: () => void;
}

interface ItemRow {
  sku: string;
  qty: string;
}

/** Manual entry of a failed inbox message (#55): new request, or an explicit repeat into an open one. */
export function RecoverInbox({ row, requests, catalog, disabled, onDone, onClose }: Props) {
  const [target, setTarget] = useState("");
  const [sender, setSender] = useState("");
  const [items, setItems] = useState<ItemRow[]>([{ sku: "", qty: "" }]);
  const [x, setX] = useState("");
  const [y, setY] = useState("");
  const [note, setNote] = useState("");
  const [casualties, setCasualties] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const eligible = requests.filter((r) => r.state === "open" || r.state === "needs_clarification");

  function setItem(i: number, patch: Partial<ItemRow>) {
    setItems(items.map((it, j) => (j === i ? { ...it, ...patch } : it)));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!target) {
      setError("Choose a target: a new request or an existing one.");
      return;
    }
    const hasX = x.trim() !== "";
    const hasY = y.trim() !== "";
    if (hasX !== hasY) {
      setError("Give both x and y, or neither.");
      return;
    }
    const body: Parameters<typeof recoverInbox>[0] = {
      inboxId: row.id,
      target,
      items: items
        .filter((it) => it.sku)
        .map((it) => ({ sku: it.sku, quantity: it.qty.trim() === "" ? null : Number(it.qty) })),
    };
    if (sender.trim()) body.sender = sender.trim();
    if (hasX && hasY) body.place = { x_km: Number(x), y_km: Number(y), ...(note.trim() ? { note: note.trim() } : {}) };
    if (casualties.trim() !== "") body.casualties = Number(casualties);
    setBusy(true);
    const reply = await recoverInbox(body);
    setBusy(false);
    if (reply.error) {
      setError(`${reply.error}${reply.message ? `: ${reply.message}` : ""}`);
      return;
    }
    const id = reply.request_id ?? (reply as { requestId?: string }).requestId ?? "";
    setSaved(id ? `Saved as ${id}` : "Saved");
    onDone();
  }

  return (
    <form className="recover" onSubmit={submit} aria-label={`Recover message ${row.id}`}>
      <blockquote className="rc-text">{row.text}</blockquote>
      {row.error && <p className="rc-err-note">{row.error}</p>}
      <fieldset disabled={disabled || busy || !!saved}>
        <label>
          Save as
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Choose…</option>
            <option value="new">New request</option>
            {eligible.map((r) => (
              <option key={r.id} value={r.id}>Repeat of {r.id} ({r.sender})</option>
            ))}
          </select>
        </label>
        <label>
          Sender
          <input value={sender} onChange={(e) => setSender(e.target.value)} />
        </label>
        {items.map((it, i) => (
          <div className="rc-row" key={i}>
            <label>
              Item
              <select value={it.sku} onChange={(e) => setItem(i, { sku: e.target.value })}>
                <option value="">None</option>
                {catalog.map((c) => (
                  <option key={c.sku} value={c.sku}>{c.name}{c.unit ? ` (${c.unit})` : ""}</option>
                ))}
              </select>
            </label>
            <label>
              Quantity (blank = unknown)
              <input type="number" min="1" step="1" value={it.qty} onChange={(e) => setItem(i, { qty: e.target.value })} />
            </label>
          </div>
        ))}
        <button type="button" className="secondary small-button" onClick={() => setItems([...items, { sku: "", qty: "" }])}>Add item</button>
        <div className="rc-row">
          <label>
            Place x (km)
            <input type="number" step="any" value={x} onChange={(e) => setX(e.target.value)} />
          </label>
          <label>
            Place y (km)
            <input type="number" step="any" value={y} onChange={(e) => setY(e.target.value)} />
          </label>
          <label>
            Place note
            <input value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <label>
            Casualties
            <input type="number" min="0" step="1" value={casualties} onChange={(e) => setCasualties(e.target.value)} />
          </label>
        </div>
      </fieldset>
      {error && <p className="rc-error" role="alert">{error}</p>}
      {saved && <p className="rc-ok" role="status">{saved}</p>}
      <div className="rc-actions">
        {!saved && (
          <button type="submit" disabled={disabled || busy}>{busy ? "Saving…" : "Save"}</button>
        )}
        <button type="button" className="secondary small-button" onClick={onClose}>{saved ? "Close" : "Cancel"}</button>
      </div>
    </form>
  );
}

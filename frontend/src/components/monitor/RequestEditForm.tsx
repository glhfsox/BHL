import { useState, type FormEvent } from "react";

import type { ItemDef, ResupplyRequest, Snapshot } from "@/monitor/types";

const fieldClass = "rounded border border-border bg-background px-2 py-1";
const buttonClass =
  "rounded border border-border px-3 py-1 font-semibold hover:bg-accent disabled:opacity-50";

interface Row {
  sku: string;
  quantity: string;
}

function initialRows(request: ResupplyRequest): Row[] {
  return [
    ...request.items.map((item) => ({ sku: item.key, quantity: String(item.requested) })),
    ...request.unclearItems.map((item) => ({ sku: item.key, quantity: "" })),
  ];
}

const numberOrNull = (text: string): number | null => (text.trim() === "" ? null : Number(text));

function sameRows(a: Row[], b: Row[]): boolean {
  return (
    a.length === b.length && a.every((r, i) => r.sku === b[i]?.sku && r.quantity === b[i]?.quantity)
  );
}

/** The catalog from the snapshot, falling back to the items the requests already name. */
function catalogOf(snapshot: Snapshot, request: ResupplyRequest): ItemDef[] {
  const known = snapshot.catalog ?? snapshot.failedInbox?.catalog;
  if (known?.length) return known;
  const byKey = new Map<string, ItemDef>();
  for (const r of [request, ...snapshot.requests]) {
    for (const item of [...r.items, ...r.unclearItems]) byKey.set(item.key, item);
  }
  return [...byKey.values()];
}

/** "R-1" from intake's "Possible repeat of R-1 (4 min ago). Confirm?", else "". */
export function repeatTarget(request: ResupplyRequest): string {
  const text = `${request.clarification?.draftQuestion ?? ""} ${request.stateNote}`;
  return /Possible repeat of (R-[\d.]+)/.exec(text)?.[1] ?? "";
}

export function RequestEditForm({
  snapshot,
  request,
  refresh,
  stale,
  onClose,
}: {
  snapshot: Snapshot;
  request: ResupplyRequest;
  refresh: () => Promise<unknown>;
  stale: boolean;
  onClose?: () => void;
}) {
  const startRows = initialRows(request);
  const startX = request.location ? String(request.location.xKm) : "";
  const startY = request.location ? String(request.location.yKm) : "";
  const startCasualties =
    request.casualties === null || request.casualties === undefined
      ? ""
      : String(request.casualties);
  const catalog = catalogOf(snapshot, request);

  const [rows, setRows] = useState<Row[]>(startRows);
  const [x, setX] = useState(startX);
  const [y, setY] = useState(startY);
  const [note, setNote] = useState("");
  const [casualties, setCasualties] = useState(startCasualties);
  const [reason, setReason] = useState("");
  const [mergeInto, setMergeInto] = useState(repeatTarget(request));
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);
  const clarifying = request.status === "needs_clarification";
  const closed = request.status === "closed";

  function changes(): Record<string, unknown> {
    const out: Record<string, unknown> = {};
    if (!sameRows(rows, startRows)) {
      out.items = rows
        .filter((row) => row.sku)
        .map((row) => ({ sku: row.sku, quantity: numberOrNull(row.quantity) }));
    }
    if (x !== startX || y !== startY || note.trim() !== "") {
      out.place = {
        x_km: numberOrNull(x),
        y_km: numberOrNull(y),
        ...(note.trim() ? { note: note.trim() } : {}),
      };
    }
    if (casualties !== startCasualties) out.casualties = numberOrNull(casualties);
    return out;
  }

  const changed = Object.keys(changes()).length > 0;

  async function send(payload: object, success: string) {
    setPending(true);
    setNotice(null);
    try {
      const response = await fetch("/api/edit-request", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = (await response.json()) as { message?: string; error?: string };
      if (response.ok || response.status === 409 || response.status === 404) await refresh();
      setNotice({
        text: response.ok
          ? success
          : result.message || result.error || "The request could not be changed.",
        error: !response.ok,
      });
    } catch {
      setNotice({
        text: "The store could not be reached. Check the request before retrying.",
        error: true,
      });
    } finally {
      setPending(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(
      {
        action: "edit",
        request_id: request.id,
        changes: changes(),
        ...(reason.trim() ? { reason_text: reason.trim() } : {}),
      },
      `Saved ${request.id}.`,
    );
  }

  const setRow = (index: number, patch: Partial<Row>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  const disabled = stale || pending;

  return (
    <section aria-label="Edit request" className="space-y-3 border-b border-border px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <h4 className="font-semibold">Edit {request.id}</h4>
        {onClose && (
          <button type="button" className={buttonClass} onClick={onClose}>
            Close
          </button>
        )}
      </div>
      {stale && <p className="text-warning">Waiting for a fresh store snapshot before editing.</p>}
      {pending && <p role="status">Saving…</p>}
      {notice && <p role={notice.error ? "alert" : "status"}>{notice.text}</p>}

      {closed ? (
        <p className="text-muted-foreground">This request is closed and cannot be edited.</p>
      ) : (
        <>
          {clarifying && (
            <div className="space-y-2 rounded border border-border p-2">
              <p className="font-semibold">Clarification</p>
              <div className="flex flex-wrap items-end gap-2">
                <button
                  type="button"
                  className={buttonClass}
                  disabled={disabled}
                  onClick={() =>
                    void send(
                      { action: "edit", request_id: request.id, changes: {} },
                      `Confirmed ${request.id} as is.`,
                    )
                  }
                >
                  Confirm as is
                </button>
                <label className="grid gap-1">
                  Merge into request
                  <input
                    value={mergeInto}
                    onChange={(e) => setMergeInto(e.target.value)}
                    placeholder="R-1"
                    className={`${fieldClass} w-28`}
                  />
                </label>
                <button
                  type="button"
                  className={buttonClass}
                  disabled={disabled || !mergeInto.trim()}
                  onClick={() =>
                    void send(
                      { action: "merge", request_id: request.id, into: mergeInto.trim() },
                      `Merged ${request.id} into ${mergeInto.trim()}.`,
                    )
                  }
                >
                  Merge into…
                </button>
              </div>
            </div>
          )}

          <form onSubmit={submit} className="space-y-3">
            <fieldset disabled={disabled} className="space-y-3">
              <legend className="sr-only">Edit request {request.id}</legend>
              <div className="space-y-2">
                {rows.map((row, index) => (
                  <div key={index} className="flex flex-wrap items-end gap-2">
                    <label className="grid gap-1">
                      Item {index + 1}
                      <select
                        value={row.sku}
                        onChange={(e) => setRow(index, { sku: e.target.value })}
                        className={fieldClass}
                      >
                        <option value="">Select an item</option>
                        {catalog.map((item) => (
                          <option key={item.key} value={item.key}>
                            {item.name}
                            {item.unit ? ` (${item.unit})` : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="grid gap-1">
                      Quantity {index + 1} (blank if unknown)
                      <input
                        type="number"
                        min="1"
                        step="1"
                        value={row.quantity}
                        onChange={(e) => setRow(index, { quantity: e.target.value })}
                        className={`${fieldClass} w-24`}
                      />
                    </label>
                    <button
                      type="button"
                      className={buttonClass}
                      aria-label={`Remove item ${index + 1}`}
                      onClick={() => setRows(rows.filter((_, i) => i !== index))}
                    >
                      Remove
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  className={buttonClass}
                  onClick={() => setRows([...rows, { sku: "", quantity: "" }])}
                >
                  Add item
                </button>
              </div>
              <div className="flex flex-wrap gap-3">
                <label className="grid gap-1">
                  Easting (km)
                  <input
                    type="number"
                    step="any"
                    value={x}
                    onChange={(e) => setX(e.target.value)}
                    className={`${fieldClass} w-24`}
                  />
                </label>
                <label className="grid gap-1">
                  Northing (km)
                  <input
                    type="number"
                    step="any"
                    value={y}
                    onChange={(e) => setY(e.target.value)}
                    className={`${fieldClass} w-24`}
                  />
                </label>
                <label className="grid gap-1">
                  Place note
                  <input
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    className={`${fieldClass} w-48`}
                  />
                </label>
                <label className="grid gap-1">
                  Casualties
                  <input
                    type="number"
                    min="0"
                    step="1"
                    value={casualties}
                    onChange={(e) => setCasualties(e.target.value)}
                    className={`${fieldClass} w-24`}
                  />
                </label>
              </div>
              <label className="grid gap-1">
                Reason
                <input
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  className={fieldClass}
                />
              </label>
              <button type="submit" className={buttonClass} disabled={!changed}>
                Save changes
              </button>
            </fieldset>
          </form>

          <div className="flex flex-wrap items-end gap-2 border-t border-border pt-2">
            <button
              type="button"
              className={buttonClass}
              disabled={disabled || !reason.trim()}
              title={reason.trim() ? undefined : "Enter a reason first"}
              onClick={() =>
                void send(
                  { action: "cancel", request_id: request.id, reason_text: reason.trim() },
                  `Cancelled ${request.id}.`,
                )
              }
            >
              Cancel request
            </button>
            <span className="text-[12px] text-muted-foreground">Uses the reason above.</span>
          </div>
        </>
      )}
    </section>
  );
}

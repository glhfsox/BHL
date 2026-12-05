import { useState, type FormEvent } from "react";

import { formatTime } from "@/monitor/derive";
import type { Snapshot } from "@/monitor/types";

const fieldClass = "rounded border border-border bg-background px-2 py-1";
const buttonClass =
  "rounded border border-border px-3 py-1 font-semibold hover:bg-accent disabled:opacity-50";

type Inbox = NonNullable<Snapshot["failedInbox"]>;

function RecoveryForm({
  message,
  catalog,
  requests,
  save,
  disabled,
}: {
  message: Inbox["messages"][number];
  catalog: Inbox["catalog"];
  requests: Snapshot["requests"];
  save: (payload: object) => Promise<void>;
  disabled: boolean;
}) {
  const [mode, setMode] = useState("");
  const [itemCount, setItemCount] = useState(1);
  const eligible = requests.filter(
    (r) => r.status === "open" || r.status === "needs_clarification",
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const number = (name: string) => {
      const value = form.get(name);
      return value ? Number(value) : null;
    };
    void save({
      inboxId: message.id,
      mode,
      requestId: mode === "repeat" ? form.get("requestId") : null,
      sender: form.get("sender"),
      xKm: number("xKm"),
      yKm: number("yKm"),
      casualties: number("casualties"),
      items: form
        .getAll("sku")
        .map((sku, index) => ({ sku, quantity: number(`quantity-${index}`) })),
    });
  }

  return (
    <form onSubmit={submit} className="space-y-3 pb-3">
      <fieldset disabled={disabled} className="space-y-3">
        <legend className="sr-only">Recover inbox message M-{message.id}</legend>
        <label className="flex flex-wrap items-center gap-2">
          Save as
          <select
            required
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className={fieldClass}
          >
            <option value="">Choose an action</option>
            <option value="new">New request</option>
            <option value="repeat">Repeat of an existing request</option>
          </select>
        </label>
        {mode === "repeat" && (
          <label className="flex flex-wrap items-center gap-2">
            Existing request
            <select name="requestId" required defaultValue="" className={fieldClass}>
              <option value="">Select a request</option>
              {eligible.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id} · {r.sender}
                </option>
              ))}
            </select>
          </label>
        )}
        {mode === "new" && (
          <div className="flex flex-wrap gap-3">
            <label className="grid gap-1">
              Sender
              <input name="sender" required className={fieldClass} />
            </label>
            <label className="grid gap-1">
              Easting (km)
              <input name="xKm" type="number" step="any" className={`${fieldClass} w-24`} />
            </label>
            <label className="grid gap-1">
              Northing (km)
              <input name="yKm" type="number" step="any" className={`${fieldClass} w-24`} />
            </label>
            <label className="grid gap-1">
              Casualties
              <input
                name="casualties"
                type="number"
                min="0"
                step="1"
                className={`${fieldClass} w-24`}
              />
            </label>
          </div>
        )}
        {mode && (
          <>
            <div className="space-y-2">
              {Array.from({ length: itemCount }, (_, index) => (
                <div key={index} className="flex flex-wrap items-end gap-2">
                  <label className="grid gap-1">
                    Item
                    <select name="sku" required defaultValue="" className={fieldClass}>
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
                    Quantity (blank if unknown)
                    <input
                      name={`quantity-${index}`}
                      type="number"
                      min="1"
                      step="1"
                      className={`${fieldClass} w-24`}
                    />
                  </label>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={buttonClass}
                onClick={() => setItemCount(itemCount + 1)}
              >
                Add item
              </button>
              {itemCount > 1 && (
                <button
                  type="button"
                  className={buttonClass}
                  onClick={() => setItemCount(itemCount - 1)}
                >
                  Remove last item
                </button>
              )}
              <button type="submit" className={buttonClass}>
                Save request
              </button>
            </div>
          </>
        )}
      </fieldset>
    </form>
  );
}

export function FailedInbox({
  inbox,
  requests,
  refresh,
  stale,
}: {
  inbox: Inbox | undefined;
  requests: Snapshot["requests"];
  refresh: () => Promise<unknown>;
  stale: boolean;
}) {
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);

  async function save(payload: object) {
    setPending(true);
    setNotice(null);
    try {
      const response = await fetch("/api/failed-inbox", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (response.ok || response.status === 409 || response.status === 404) await refresh();
      setNotice({
        text: response.ok
          ? `Saved request ${result.requestId}.`
          : result.message ||
            (response.status === 409 || response.status === 404
              ? "This inbox message is no longer available."
              : "The request could not be saved."),
        error: !response.ok,
      });
    } catch {
      setNotice({
        text: "The store could not be reached. Check the inbox before retrying.",
        error: true,
      });
    } finally {
      setPending(false);
    }
  }

  if (!inbox?.messages.length && !notice) return null;
  return (
    <section
      aria-label="Failed inbox"
      className="space-y-2 border-b border-border bg-card px-4 py-3"
    >
      <h2 className="font-semibold">
        Failed inbox {inbox?.messages.length ? `(${inbox.messages.length})` : ""}
      </h2>
      {stale && inbox && (
        <p className="text-warning">Waiting for a fresh store snapshot before editing.</p>
      )}
      {pending && <p role="status">Saving request…</p>}
      {notice && <p role={notice.error ? "alert" : "status"}>{notice.text}</p>}
      {inbox?.messages.map((message) => (
        <details key={message.id} className="rounded border border-border px-3">
          <summary className="cursor-pointer py-2 font-medium">
            M-{message.id} · {formatTime(message.receivedAt)}
          </summary>
          <blockquote className="my-2 whitespace-pre-wrap">{message.text}</blockquote>
          {message.error && <p className="mb-3 text-warning">{message.error}</p>}
          <RecoveryForm
            message={message}
            catalog={inbox.catalog}
            requests={requests}
            save={save}
            disabled={stale || pending}
          />
        </details>
      ))}
    </section>
  );
}

/** Intake backlog: how many inbox rows wait for the agent or failed, and the waiting ones. */
export function IntakeBacklog({ inbox }: { inbox: Snapshot["inbox"] }) {
  if (inbox.pendingCount === 0 && inbox.failedCount === 0) return null;
  return (
    <section aria-label="Intake backlog" className="border-b border-border bg-card px-4 py-2">
      <p className="flex flex-wrap gap-x-4 font-semibold">
        <span>Intake backlog</span>
        <span>
          Pending <span data-testid="pending-count">{inbox.pendingCount}</span>
        </span>
        <span className={inbox.failedCount > 0 ? "text-destructive" : undefined}>
          Failed <span data-testid="failed-count">{inbox.failedCount}</span>
        </span>
      </p>
      {inbox.pending.length > 0 && (
        <details className="mt-1">
          <summary className="w-fit cursor-pointer text-muted-foreground">
            Show pending messages
          </summary>
          <ul aria-label="Pending inbox messages" className="mt-1 flex flex-col gap-1">
            {inbox.pending.map((row) => (
              <li key={row.id} className="border-b border-border/60 pb-1">
                <span className="text-[11px] text-muted-foreground">
                  #{row.id} · {formatTime(row.receivedAt)}
                  {row.attempts > 0 ? ` · ${row.attempts} tries` : ""}
                  {row.error ? ` · ${row.error}` : ""}
                </span>
                <p>{row.text}</p>
              </li>
            ))}
          </ul>
          {inbox.pendingCount > inbox.pending.length && (
            <p className="text-[11px] text-muted-foreground">
              Showing {inbox.pending.length} of {inbox.pendingCount}.
            </p>
          )}
        </details>
      )}
    </section>
  );
}

import { createContext, useContext, useState, type FormEvent } from "react";

import type { FleetDrone, OpenProposal, SpoolStock } from "@/monitor/types";

/** Drones and spools the editor may offer; provided once by the page from the snapshot. */
const ResourcesContext = createContext<{ fleet: FleetDrone[]; spools: SpoolStock[] }>({
  fleet: [],
  spools: [],
});
export const ProposalResources = ResourcesContext.Provider;

/** What the operator changed; every key is optional (the store contract of #85). */
export interface ProposalChanges {
  drone_id?: string;
  spool_type_id?: string;
  items?: Record<string, number>;
}

const fieldClass = "rounded border border-border bg-background px-2 py-1";
const buttonClass =
  "rounded border border-border px-3 py-1 font-semibold hover:bg-accent disabled:opacity-50";
const primaryClass =
  "rounded border border-foreground bg-foreground px-3 py-1 font-semibold text-background hover:opacity-90 disabled:opacity-50";

const REASONS = [
  { value: "skip", label: "Skip for now" },
  { value: "drone_unavailable", label: "Drone unavailable" },
  { value: "hold", label: "Hold request" },
  { value: "other", label: "Other" },
] as const;

type Notice = { text: string; error: boolean };

function ProposalCard({
  proposal,
  itemName,
  decide,
  disabled,
}: {
  proposal: OpenProposal;
  itemName: (sku: string) => string;
  decide: (
    proposal: OpenProposal,
    decision: string,
    reasonText?: string,
    changes?: ProposalChanges,
  ) => Promise<void>;
  disabled: boolean;
}) {
  const { fleet, spools } = useContext(ResourcesContext);
  const [rejecting, setRejecting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [drone, setDrone] = useState(proposal.droneId);
  const [spool, setSpool] = useState(proposal.spoolTypeId);
  const [qty, setQty] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(proposal.items).map(([sku, n]) => [sku, String(n)])),
  );
  const droneOptions = fleet
    .filter((d) => d.status === "ready" || d.droneId === proposal.droneId)
    .map((d) => d.droneId);
  if (!droneOptions.includes(proposal.droneId)) droneOptions.unshift(proposal.droneId);
  const spoolOptions = spools
    .filter((s) => s.onHand > 0 || s.spoolTypeId === proposal.spoolTypeId)
    .map((s) => s.spoolTypeId);
  if (!spoolOptions.includes(proposal.spoolTypeId)) spoolOptions.unshift(proposal.spoolTypeId);
  const skus = Object.keys(proposal.items);
  const quantities = Object.fromEntries(
    skus.map((sku) => [sku, Math.trunc(Number(qty[sku] ?? "0"))]),
  );
  const badQty = skus.some(
    (sku) => !Number.isFinite(quantities[sku]) || (quantities[sku] ?? 0) < 0,
  );
  const itemsChanged = skus.some((sku) => quantities[sku] !== proposal.items[sku]);
  const noLoad = skus.every((sku) => (quantities[sku] ?? 0) === 0);

  function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (badQty || noLoad) return;
    const changes: ProposalChanges = {};
    if (drone !== proposal.droneId) changes.drone_id = drone;
    if (spool !== proposal.spoolTypeId) changes.spool_type_id = spool;
    if (itemsChanged) {
      changes.items = Object.fromEntries(
        skus.filter((sku) => (quantities[sku] ?? 0) > 0).map((sku) => [sku, quantities[sku] ?? 0]),
      );
    }
    void decide(proposal, "approve", undefined, Object.keys(changes).length ? changes : undefined);
  }
  const [reason, setReason] = useState<string>("skip");
  const [text, setText] = useState("");
  const blocked = reason === "other" && text.trim() === "";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (blocked) return;
    void decide(proposal, reason, text.trim() || undefined);
  }

  const items = Object.entries(proposal.items)
    .map(([sku, qty]) => `${itemName(sku)} × ${qty}`)
    .join(", ");

  return (
    <article
      aria-label={`Proposal ${proposal.id}`}
      className="space-y-2 rounded border border-border px-3 py-2"
    >
      <h4 className="font-semibold">
        Agent proposal · attempt {proposal.attempt}
        <span className="font-normal text-muted-foreground"> · {proposal.requestId}</span>
      </h4>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
        <dt className="text-muted-foreground">Drone</dt>
        <dd className="font-semibold">
          {proposal.droneId} · spool {proposal.spoolTypeId}
        </dd>
        <dt className="text-muted-foreground">Items</dt>
        <dd className="font-semibold">{items || "none"}</dd>
        <dt className="text-muted-foreground">Distance</dt>
        <dd className="font-semibold">{proposal.distanceKm} km</dd>
        <dt className="text-muted-foreground">Cargo</dt>
        <dd className="font-semibold">{proposal.cargoKg} kg</dd>
        <dt className="text-muted-foreground">Score</dt>
        <dd className="font-semibold">{proposal.scoreTotal ?? "n/a"}</dd>
      </dl>
      <ul aria-label="Flight checks" className="space-y-0.5 text-[12px]">
        {proposal.checks.map((c) => (
          <li key={c.check} className={c.ok ? "text-muted-foreground" : "text-warning"}>
            <span className="font-semibold">
              {c.ok ? "OK" : "FAILED"} · {c.check}
            </span>
            {c.detail ? ` · ${c.detail}` : ""}
          </li>
        ))}
      </ul>
      {proposal.card && (
        <details>
          <summary className="w-fit cursor-pointer text-muted-foreground">
            As shown in the IDE
          </summary>
          <pre className="mt-1 overflow-auto text-[12px] whitespace-pre-wrap">{proposal.card}</pre>
        </details>
      )}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className={primaryClass}
          disabled={disabled}
          onClick={() => void decide(proposal, "approve")}
        >
          Approve
        </button>
        <button
          type="button"
          className={buttonClass}
          disabled={disabled}
          onClick={() => setEditing(!editing)}
        >
          Edit &amp; approve
        </button>
        <button
          type="button"
          className={buttonClass}
          disabled={disabled}
          onClick={() => setRejecting(!rejecting)}
        >
          Reject…
        </button>
      </div>
      {editing && (
        <form onSubmit={submitEdit} className="flex flex-wrap items-end gap-2">
          <fieldset disabled={disabled} className="flex flex-wrap items-end gap-2">
            <legend className="sr-only">Edit proposal {proposal.id}</legend>
            <label className="grid gap-1">
              Drone
              <select
                value={drone}
                onChange={(e) => setDrone(e.target.value)}
                className={fieldClass}
              >
                {droneOptions.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-1">
              Spool
              <select
                value={spool}
                onChange={(e) => setSpool(e.target.value)}
                className={fieldClass}
              >
                {spoolOptions.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </label>
            {skus.map((sku) => (
              <label key={sku} className="grid gap-1">
                {itemName(sku)} (0 = not flown)
                <input
                  type="number"
                  min={0}
                  step={1}
                  value={qty[sku] ?? ""}
                  onChange={(e) => setQty({ ...qty, [sku]: e.target.value })}
                  className={`${fieldClass} w-20`}
                />
              </label>
            ))}
            <button type="submit" className={primaryClass} disabled={badQty || noLoad}>
              Approve with changes
            </button>
          </fieldset>
        </form>
      )}
      {rejecting && (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
          <fieldset disabled={disabled} className="flex flex-wrap items-end gap-2">
            <legend className="sr-only">Reject proposal {proposal.id}</legend>
            <label className="grid gap-1">
              Reason
              <select
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className={fieldClass}
              >
                {REASONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-1">
              Note
              <input
                value={text}
                onChange={(e) => setText(e.target.value)}
                className={fieldClass}
              />
            </label>
            <button type="submit" className={buttonClass} disabled={blocked}>
              Reject proposal
            </button>
          </fieldset>
        </form>
      )}
    </article>
  );
}

/** Open proposals for one request, with the notice of the last decision (it outlives the card). */
export function ProposalPanel({
  proposals,
  itemName = (sku) => sku,
  refresh,
  stale,
}: {
  proposals: OpenProposal[];
  itemName?: (sku: string) => string;
  refresh: () => Promise<unknown>;
  stale: boolean;
}) {
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);

  async function decide(
    proposal: OpenProposal,
    decision: string,
    reasonText?: string,
    changes?: ProposalChanges,
  ) {
    setPending(true);
    setNotice(null);
    try {
      const response = await fetch("/api/decide", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          proposal_id: proposal.id,
          decision,
          ...(reasonText ? { reason_text: reasonText } : {}),
          ...(changes ? { changes } : {}),
        }),
      });
      const result = await response.json();
      if (response.ok || response.status === 409 || response.status === 404) await refresh();
      let text: string;
      if (response.ok) {
        if (decision === "approve") {
          text = `Approved · flight ${result.flight_id}`;
          if (result.new_request_id)
            text += ` · ${result.new_request_id} created for the unclear items`;
        } else {
          const label = REASONS.find((r) => r.value === decision)?.label ?? decision;
          text = `Rejected (${label}).`;
          if (result.unchanged) text += ` ${result.unchanged}`;
        }
      } else if (result.error === "already_decided") {
        text = `Already decided elsewhere (${result.message ?? "proposal closed"}).`;
      } else if (response.status === 409) {
        // An approve refusal: the store wrote proposal_refused and the agent proposes again.
        text = `Flight refused: ${result.message ?? result.error}. The agent will propose again.`;
      } else if (response.status === 404) {
        text = "This proposal is no longer open.";
      } else if (response.status === 503) {
        text = "The store is busy or unavailable. Try again.";
      } else {
        text = result.message || "The decision could not be saved.";
      }
      setNotice({ text, error: !response.ok });
    } catch {
      setNotice({
        text: "The store could not be reached. Check the proposal before retrying.",
        error: true,
      });
    } finally {
      setPending(false);
    }
  }

  if (proposals.length === 0 && !notice) return null;
  return (
    <div className="space-y-2 border-b border-border px-3 py-2.5">
      {stale && proposals.length > 0 && (
        <p className="text-warning">Waiting for a fresh store snapshot before deciding.</p>
      )}
      {pending && <p role="status">Saving decision…</p>}
      {notice && <p role={notice.error ? "alert" : "status"}>{notice.text}</p>}
      {proposals.map((proposal) => (
        <ProposalCard
          key={proposal.id}
          proposal={proposal}
          itemName={itemName}
          decide={decide}
          disabled={stale || pending}
        />
      ))}
    </div>
  );
}

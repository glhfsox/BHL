import { useState } from "react";
import { agent } from "../lib/api";
import type { Snapshot } from "../lib/api";

export const AGENT_ERRORS: Record<string, string> = {
  round_running: "A round is already running.",
  agent_unavailable: "The agent is not available (is ai/run-cli.sh installed and Ollama running?).",
};

export function replyText(r: { ok?: boolean; text?: string; error?: string; message?: string }): { ok: boolean; text: string } {
  if (r.ok) return { ok: true, text: r.text ?? "Done." };
  const base = r.error ? (AGENT_ERRORS[r.error] ?? r.error) : "failed";
  return { ok: false, text: r.message ? `${base} ${r.message}` : base };
}

export function AgentPanel({ snapshot, stale, onSelect, onDone }: { snapshot: Snapshot; stale: boolean; onSelect: (id: string) => void; onDone: () => void }) {
  const running = snapshot.agent?.roundRunning ?? false;
  const lines = snapshot.agent?.lastOutput ?? [];
  const demo = snapshot.source === "demo";
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string }>();
  const [logOpen, setLogOpen] = useState(false);

  const ask = async () => {
    setBusy(true);
    setMsg(undefined);
    const r = await agent({ command: "next" });
    setMsg(replyText(r));
    setBusy(false);
    onDone();
  };

  return (
    <section className="card agent-panel" aria-label="Agent">
      <div className="card-head">
        <h2>Agent</h2>
        <button type="button" className="secondary ap-ask" disabled={running || busy || stale || demo} onClick={ask}>
          Ask agent for proposals
        </button>
        {running && <span className="small muted">Round running… waiting for your decisions</span>}
        {(stale || demo) && !running && <span className="small muted">{demo ? "Demo data: not connected." : "Stale: reconnecting."}</span>}
      </div>
      {msg && <p className={msg.ok ? "ap-info" : "ap-error"} role={msg.ok ? "status" : "alert"}>{msg.text}</p>}
      {snapshot.proposals.length > 0 && (
        <div className="ap-proposals">
          <b>{snapshot.proposals.length} open proposal{snapshot.proposals.length > 1 ? "s" : ""}:</b>
          {snapshot.proposals.map((p) => (
            <button key={p.id} type="button" className="chip" onClick={() => onSelect(p.requestId)}>
              {p.requestId} · {p.droneId}
            </button>
          ))}
        </div>
      )}
      <button type="button" className="d-toggle" aria-expanded={logOpen} onClick={() => setLogOpen(!logOpen)}>
        {logOpen ? "▼" : "▶"} Agent log
      </button>
      {logOpen && <pre className="ap-log">{lines.length ? lines.join("\n") : "(nothing yet)"}</pre>}
    </section>
  );
}

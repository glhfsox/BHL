import { useState } from "react";
import type { CatalogItem, FailedInboxRow } from "../lib/api";
import type { InboxMessage, Request } from "../lib/types";
import { RecoverInbox } from "./RecoverInbox";

interface Props {
  summary: { received: number; waiting: number; waitingEta: string; failed: number; question: number };
  messages: InboxMessage[];
  onSelect: (id: string) => void;
  failedInbox?: FailedInboxRow[];
  requests?: Request[];
  catalog?: CatalogItem[];
  stale?: boolean;
  demo?: boolean;
  onDone?: () => void;
}

export function Messages({ summary: s, messages, onSelect, failedInbox = [], requests = [], catalog = [], stale = false, demo = false, onDone }: Props) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <section id="messages" className="card" aria-label="Messages">
      <div className="card-head">
        <h2>Messages</h2>
        <span><b>{s.received}</b> received</span>
        <span><b>{s.waiting}</b> waiting for intake <span className="muted">({s.waitingEta})</span></span>
        <span><b>{s.failed}</b> failed</span>
        <span><b>{s.question}</b> ended in a question</span>
      </div>
      {failedInbox.length > 0 && (
        <div className="failed-inbox" aria-label="Failed messages">
          <h3>Failed messages ({failedInbox.length})</h3>
          {failedInbox.map((row) => (
            <div key={row.id} className="fi-row">
              <div className="fi-head">
                <span className="muted">M-{row.id} {row.receivedAt.slice(11, 16)}</span>
                <span className="fi-text">{row.text}</span>
                <span className="muted">{row.error}</span>
                {open !== row.id && (
                  <button type="button" className="secondary small-button" disabled={stale || demo} onClick={() => setOpen(row.id)}>Recover…</button>
                )}
              </div>
              {open === row.id && (
                <RecoverInbox
                  row={row}
                  requests={requests}
                  catalog={catalog}
                  disabled={stale || demo}
                  onDone={() => onDone?.()}
                  onClose={() => setOpen(null)}
                />
              )}
            </div>
          ))}
        </div>
      )}
      <div className="scroll-x">
        <table className="table">
          <thead>
            <tr><th>Time</th><th>Sender</th><th>Message</th><th>Result</th><th /></tr>
          </thead>
          <tbody>
            {messages.map((m, i) => (
              <tr key={i}>
                <td>{m.time}</td>
                <td>{m.sender}</td>
                <td>{m.text}</td>
                <td className={m.failed ? "strong" : undefined}>{m.result}</td>
                <td className="num">
                  {m.requestId && (
                    <button type="button" className="row-link" onClick={() => onSelect(m.requestId!)}>{m.requestId}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

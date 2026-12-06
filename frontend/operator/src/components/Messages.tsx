import type { InboxMessage } from "../lib/types";

interface Props {
  summary: { received: number; waiting: number; waitingEta: string; failed: number; question: number };
  messages: InboxMessage[];
  onSelect: (id: string) => void;
}

export function Messages({ summary: s, messages, onSelect }: Props) {
  return (
    <section id="messages" className="card" aria-label="Messages">
      <div className="card-head">
        <h2>Messages</h2>
        <span><b>{s.received}</b> received</span>
        <span><b>{s.waiting}</b> waiting for intake <span className="muted">({s.waitingEta})</span></span>
        <span><b>{s.failed}</b> failed</span>
        <span><b>{s.question}</b> ended in a question</span>
      </div>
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
                  {m.failed && <button type="button" className="secondary small-button">Recover…</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

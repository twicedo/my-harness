import type { ApprovalRequestPayload } from "../types";
import type { ApprovalAction } from "../types";

interface Props {
  queue: ApprovalRequestPayload[];
  busy: boolean;
  onDecision: (requestId: string, action: ApprovalAction) => void;
}

export default function QueuePane({ queue, busy, onDecision }: Props) {
  return (
    <section className="pane" id="queue">
      <h2>QUEUE</h2>
      {queue.length === 0 ? (
        <div className="dim">no pending approvals</div>
      ) : (
        <ul className="queue">
          {queue.map((q) => (
            <li key={q.request_id} className={`approval tier${q.tier}`}>
              <div className="approval-head">
                <span className="badge">T{q.tier}</span>
                <code>{q.tool}</code>
                <span className="summary">{q.summary}</span>
              </div>
              <div className="approval-actions">
                <button disabled={busy} onClick={() => onDecision(q.request_id, "allow")}>
                  allow (y)
                </button>
                <button disabled={busy} className="danger" onClick={() => onDecision(q.request_id, "deny")}>
                  deny (n)
                </button>
                <button disabled={busy} onClick={() => onDecision(q.request_id, "always_allow")}>
                  always (a)
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

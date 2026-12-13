import type { ApprovalAction, ApprovalRequestPayload } from "../types";

export default function ApprovalModal({
  request,
  onDecision,
}: {
  request: ApprovalRequestPayload;
  onDecision: (requestId: string, action: ApprovalAction) => void;
}) {
  return (
    <div className="modal-backdrop">
      <div className="modal">
        <h3>⚠ destructive action — approval required</h3>
        <dl>
          <dt>tool</dt>
          <dd>
            <code>{request.tool}</code>
          </dd>
          <dt>target</dt>
          <dd>{request.summary}</dd>
          <dt>request</dt>
          <dd>{request.request_id}</dd>
        </dl>
        <div className="approval-actions">
          <button onClick={() => onDecision(request.request_id, "allow")}>allow</button>
          <button className="danger" onClick={() => onDecision(request.request_id, "deny")}>
            deny
          </button>
          <button onClick={() => onDecision(request.request_id, "always_allow")}>always allow {request.tool}</button>
        </div>
      </div>
    </div>
  );
}

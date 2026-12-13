export type Mode = "watch" | "steer" | "pair";
export type ApprovalAction = "allow" | "deny" | "always_allow";
export type PlanStatus = "pending" | "active" | "done";
export type BeatKind = "decision" | "note" | "narration";
export type EventType =
  | "beat"
  | "tool_call"
  | "tool_result"
  | "edit_proposal"
  | "approval_request"
  | "approval_response"
  | "plan_update"
  | "context_usage"
  | "checkpoint"
  | "whisper"
  | "mode_change";

export interface BeatPayload {
  seq: number;
  kind: BeatKind;
  text: string;
  tokens: number;
}

export interface ToolCallPayload {
  call_id: string;
  tool: string;
  summary: string;
  detail: string;
  file: string | null;
}

export interface ToolResultPayload {
  call_id: string;
  ok: boolean;
  exit_code: number | null;
  duration_ms: number;
  output_excerpt: string;
  tokens: number;
}

export interface EditHunk {
  old: string;
  new: string;
}

export interface EditProposalPayload {
  proposal_id: string;
  path: string;
  language: string;
  hunks: EditHunk[];
  added: number;
  removed: number;
}

export interface ApprovalRequestPayload {
  request_id: string;
  tier: 1 | 2 | 3;
  tool: string;
  summary: string;
  proposal_id: string | null;
}

export interface PlanStep {
  id: string;
  title: string;
  status: PlanStatus;
  elapsed_s: number | null;
}

export interface ContextUsagePayload {
  tokens: number;
  budget: number;
  segments: Record<"sys" | "tools" | "chat" | "files", number>;
}

export interface CheckpointPayload {
  checkpoint_id: string;
  event_id: string;
  label: string;
}

export interface WhisperPayload {
  whisper_id: string;
  text: string;
  delivered: boolean;
  delivered_at: number | null;
}

export type Payload =
  | BeatPayload
  | ToolCallPayload
  | ToolResultPayload
  | EditProposalPayload
  | ApprovalRequestPayload
  | PlanStep[]
  | ContextUsagePayload
  | CheckpointPayload
  | WhisperPayload
  | Mode;

export interface Envelope {
  id: string;
  session_time: number;
  type: EventType;
  payload: Payload;
}

export type ServerMessage = Envelope | { type: "driver_done" } | { type: "driver_error"; error: string };

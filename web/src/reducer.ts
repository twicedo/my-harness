import type {
  ApprovalRequestPayload,
  CheckpointPayload,
  ContextUsagePayload,
  EditProposalPayload,
  Envelope,
  Mode,
  ToolCallPayload,
  ToolResultPayload,
  WhisperPayload,
} from "./types";

export interface ThreadEntry {
  sessionTime: number;
  eventId: string;
  kind: string;
  text: string;
  callId?: string;
  ok?: boolean;
  durationMs?: number;
}

export interface LedgerEntry {
  proposal_id: string;
  path: string;
  added: number;
  removed: number;
}

export interface AppState {
  lastEventId: string | null;
  sessionTime: number;
  started: boolean;
  focusPath: string | null;
  focusModified: boolean;
  beats: { seq: number; kind: string; text: string; tokens: number }[];
  thread: ThreadEntry[];
  toolCalls: Record<string, ToolCallPayload>;
  toolResults: Record<string, ToolResultPayload>;
  plan: { id: string; title: string; status: string }[];
  queue: ApprovalRequestPayload[];
  pendingModal: ApprovalRequestPayload | null;
  alwaysAllow: Set<string>;
  ghost: EditProposalPayload | null;
  ghostRequestId: string | null;
  context: ContextUsagePayload | null;
  tokenHistory: [number, number][];
  tokensTotal: number;
  added: number;
  removed: number;
  ledger: LedgerEntry[];
  checkpoints: CheckpointPayload[];
  whispers: WhisperPayload[];
  mode: Mode;
}

export function initialState(): AppState {
  return {
    lastEventId: null,
    sessionTime: 0,
    started: false,
    focusPath: null,
    focusModified: false,
    beats: [],
    thread: [],
    toolCalls: {},
    toolResults: {},
    plan: [],
    queue: [],
    pendingModal: null,
    alwaysAllow: new Set(),
    ghost: null,
    ghostRequestId: null,
    context: null,
    tokenHistory: [],
    tokensTotal: 0,
    added: 0,
    removed: 0,
    ledger: [],
    checkpoints: [],
    whispers: [],
    mode: "steer",
  };
}

function applyGhost(s: AppState) {
  const g = s.ghost;
  if (!g) return;
  s.added += g.added;
  s.removed += g.removed;
  s.ledger.push({ proposal_id: g.proposal_id, path: g.path, added: g.added, removed: g.removed });
}

export function reduce(state: AppState, ev: Envelope): AppState {
  const s: AppState = {
    ...state,
    beats: [...state.beats],
    thread: [...state.thread],
    plan: [...state.plan],
    queue: [...state.queue],
    tokenHistory: [...state.tokenHistory],
    checkpoints: [...state.checkpoints],
    whispers: [...state.whispers],
    ledger: [...state.ledger],
    toolCalls: { ...state.toolCalls },
    toolResults: { ...state.toolResults },
    alwaysAllow: new Set(state.alwaysAllow),
  };
  s.lastEventId = ev.id;
  s.sessionTime = Math.max(state.sessionTime, ev.session_time);
  s.started = true;

  const p = ev.payload as never;
  switch (ev.type) {
    case "beat": {
      const b = p as { seq: number; kind: string; text: string; tokens: number };
      s.beats.push(b);
      s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: b.kind, text: b.text });
      if (b.tokens) {
        s.tokensTotal += b.tokens;
        s.tokenHistory.push([ev.session_time, s.tokensTotal]);
      }
      break;
    }
    case "tool_call": {
      const c = p as ToolCallPayload;
      s.toolCalls[c.call_id] = c;
      if (c.file) {
        s.focusPath = c.file;
        s.focusModified = false;
      }
      s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: "tool_call", text: c.summary, callId: c.call_id });
      break;
    }
    case "tool_result": {
      const r = p as ToolResultPayload;
      s.toolResults[r.call_id] = r;
      if (r.tokens) {
        s.tokensTotal += r.tokens;
        s.tokenHistory.push([ev.session_time, s.tokensTotal]);
      }
      const call = s.toolCalls[r.call_id];
      s.thread.push({
        sessionTime: ev.session_time,
        eventId: ev.id,
        kind: "tool_result",
        text: call ? call.summary : r.call_id,
        callId: r.call_id,
        ok: r.ok,
        durationMs: r.duration_ms,
      });
      break;
    }
    case "edit_proposal": {
      const g = p as EditProposalPayload;
      s.focusPath = g.path;
      s.focusModified = true;
      s.ghost = g;
      s.ghostRequestId = null;
      s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: "edit", text: g.path });
      break;
    }
    case "approval_request": {
      const q = p as ApprovalRequestPayload;
      if (q.tier >= 3) s.pendingModal = q;
      else s.queue.push(q);
      if (q.proposal_id && s.ghost && s.ghost.proposal_id === q.proposal_id) s.ghostRequestId = q.request_id;
      s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: "approval_request", text: q.summary });
      break;
    }
    case "approval_response": {
      const resp = p as { request_id: string; action: string };
      s.queue = s.queue.filter((q) => q.request_id !== resp.request_id);
      if (s.pendingModal && s.pendingModal.request_id === resp.request_id) s.pendingModal = null;
      if (resp.action === "always_allow") {
        const req =
          state.queue.find((q) => q.request_id === resp.request_id) ??
          (state.pendingModal && state.pendingModal.request_id === resp.request_id ? state.pendingModal : undefined);
        if (req) s.alwaysAllow.add(req.tool);
      }
      if (s.ghostRequestId === resp.request_id) {
        if (resp.action === "allow" || resp.action === "always_allow") applyGhost(s);
        s.ghost = null;
        s.ghostRequestId = null;
      }
      s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: "approval", text: `${resp.action} ${resp.request_id}` });
      break;
    }
    case "plan_update": {
      const pu = p as { steps: { id: string; title: string; status: string }[] };
      s.plan = pu.steps;
      break;
    }
    case "context_usage": {
      const c = p as ContextUsagePayload;
      s.context = c;
      s.tokensTotal = Math.max(s.tokensTotal, c.tokens);
      s.tokenHistory.push([ev.session_time, c.tokens]);
      break;
    }
    case "checkpoint":
      s.checkpoints.push(p as CheckpointPayload);
      break;
    case "whisper": {
      const w = p as WhisperPayload;
      const existing = s.whispers.some((x) => x.whisper_id === w.whisper_id);
      if (existing) {
        s.whispers = s.whispers.map((x) => (x.whisper_id === w.whisper_id ? w : x));
        if (w.delivered) {
          s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: "whisper_delivered", text: w.text });
        }
      } else {
        s.whispers.push(w);
        s.thread.push({ sessionTime: ev.session_time, eventId: ev.id, kind: "whisper", text: w.text });
      }
      break;
    }
    case "mode_change": {
      const mc = p as { mode: Mode };
      s.mode = mc.mode;
      break;
    }
  }
  return s;
}

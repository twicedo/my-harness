"""Pure reducer: events -> AppState. No rendering, no IO."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from .events import (
    AnyEvent,
    ApprovalRequestPayload,
    BeatPayload,
    CheckpointPayload,
    ContextUsagePayload,
    EditProposalPayload,
    Mode,
    PlanStep,
    ToolCallPayload,
    ToolResultPayload,
    WhisperPayload,
)

QueueItem = ApprovalRequestPayload
LedgerEntry = dict


@dataclass
class ThreadEntry:
    session_time: float
    event_id: str
    kind: str
    text: str
    call_id: str | None = None
    ok: bool | None = None
    duration_ms: int | None = None


@dataclass
class AppState:
    last_event_id: str | None = None
    session_time: float = 0.0
    started: bool = False

    focus_path: str | None = None
    focus_modified: bool = False

    beats: list[BeatPayload] = field(default_factory=list)
    thread: list[ThreadEntry] = field(default_factory=list)

    tool_calls: dict[str, ToolCallPayload] = field(default_factory=dict)
    tool_results: dict[str, ToolResultPayload] = field(default_factory=dict)

    plan: list[PlanStep] = field(default_factory=list)

    queue: list[QueueItem] = field(default_factory=list)
    pending_modal: QueueItem | None = None
    always_allow: set[str] = field(default_factory=set)

    ghost: EditProposalPayload | None = None
    ghost_request_id: str | None = None

    context: ContextUsagePayload | None = None
    token_history: list[tuple[float, int]] = field(default_factory=list)
    tokens_total: int = 0

    added: int = 0
    removed: int = 0
    ledger: list[LedgerEntry] = field(default_factory=list)

    checkpoints: list[CheckpointPayload] = field(default_factory=list)
    forks: list[dict] = field(default_factory=list)

    whispers: list[WhisperPayload] = field(default_factory=list)
    mode: Mode = "watch"

    evicted: set[str] = field(default_factory=set)


def reduce(state: AppState, event: AnyEvent) -> AppState:
    s = copy.copy(state)
    s.beats = list(state.beats)
    s.thread = list(state.thread)
    s.plan = list(state.plan)
    s.queue = list(state.queue)
    s.token_history = list(state.token_history)
    s.checkpoints = list(state.checkpoints)
    s.whispers = list(state.whispers)
    s.ledger = list(state.ledger)
    s.tool_calls = dict(state.tool_calls)
    s.tool_results = dict(state.tool_results)
    s.always_allow = set(state.always_allow)
    s.evicted = set(state.evicted)
    s.forks = list(state.forks)

    s.last_event_id = event.id
    s.session_time = max(state.session_time, event.session_time)
    s.started = True
    t = event.type
    p = event.payload

    if t == "beat":
        s.beats.append(p)
        s.thread.append(
            ThreadEntry(event.session_time, event.id, p.kind, p.text)
        )
        if p.tokens:
            s.tokens_total += p.tokens
            s.token_history.append((event.session_time, s.tokens_total))
    elif t == "tool_call":
        s.tool_calls[p.call_id] = p
        if p.file:
            s.focus_path = p.file
            s.focus_modified = False
        s.thread.append(
            ThreadEntry(event.session_time, event.id, "tool_call", p.summary, call_id=p.call_id)
        )
    elif t == "tool_result":
        s.tool_results[p.call_id] = p
        if p.tokens:
            s.tokens_total += p.tokens
            s.token_history.append((event.session_time, s.tokens_total))
        call = s.tool_calls.get(p.call_id)
        summary = call.summary if call else p.call_id
        s.thread.append(
            ThreadEntry(
                event.session_time,
                event.id,
                "tool_result",
                summary,
                call_id=p.call_id,
                ok=p.ok,
                duration_ms=p.duration_ms,
            )
        )
    elif t == "edit_proposal":
        s.focus_path = p.path
        s.focus_modified = True
        s.ghost = p
        s.ghost_request_id = None
        s.thread.append(ThreadEntry(event.session_time, event.id, "edit", p.path))
    elif t == "approval_request":
        if p.tier >= 3:
            s.pending_modal = p
        else:
            s.queue.append(p)
        if p.proposal_id and s.ghost and s.ghost.proposal_id == p.proposal_id:
            s.ghost_request_id = p.request_id
        s.thread.append(ThreadEntry(event.session_time, event.id, "approval_request", p.summary))
    elif t == "approval_response":
        s.queue = [q for q in s.queue if q.request_id != p.request_id]
        if s.pending_modal and s.pending_modal.request_id == p.request_id:
            s.pending_modal = None
        if p.action == "always_allow":
            req = next((q for q in state.queue if q.request_id == p.request_id), state.pending_modal)
            if req is not None:
                s.always_allow.add(req.tool)
        if s.ghost_request_id == p.request_id:
            if p.action in ("allow", "always_allow"):
                s = _apply_ghost(s)
            s.ghost = None
            s.ghost_request_id = None
        s.thread.append(ThreadEntry(event.session_time, event.id, "approval", f"{p.action} {p.request_id}"))
    elif t == "plan_update":
        s.plan = list(p.steps)
    elif t == "context_usage":
        s.context = p
        s.tokens_total = max(s.tokens_total, p.tokens)
        s.token_history.append((event.session_time, p.tokens))
    elif t == "checkpoint":
        s.checkpoints.append(p)
    elif t == "whisper":
        existing = next((w for w in s.whispers if w.whisper_id == p.whisper_id), None)
        if existing is not None:
            s.whispers = [
                p if w.whisper_id == p.whisper_id else w for w in s.whispers
            ]
            if p.delivered:
                s.thread.append(
                    ThreadEntry(event.session_time, event.id, "whisper_delivered", p.text)
                )
        else:
            s.whispers.append(p)
            s.thread.append(ThreadEntry(event.session_time, event.id, "whisper", p.text))
    elif t == "mode_change":
        s.mode = p.mode
    else:
        raise ValueError(f"unknown event type: {t}")

    return s


def _apply_ghost(s: AppState) -> AppState:
    g = s.ghost
    assert g is not None
    s.added += g.added
    s.removed += g.removed
    s.ledger.append(
        {
            "proposal_id": g.proposal_id,
            "path": g.path,
            "added": g.added,
            "removed": g.removed,
            "at": s.session_time,
        }
    )
    s.focus_modified = True
    return s


def replay(events: list[AnyEvent], state: AppState | None = None) -> AppState:
    s = state if state is not None else AppState()
    for e in events:
        s = reduce(s, e)
    return s


def undo_last(state: AppState) -> AppState:
    if not state.ledger:
        return state
    s = copy.copy(state)
    s.ledger = list(state.ledger)
    entry = s.ledger.pop()
    s.added = max(0, state.added - entry["added"])
    s.removed = max(0, state.removed - entry["removed"])
    return s


def fork_from(state: AppState, checkpoint_id: str) -> AppState:
    s = copy.copy(state)
    s.forks = list(state.forks)
    s.forks.append({"checkpoint_id": checkpoint_id, "at": state.session_time})
    return s

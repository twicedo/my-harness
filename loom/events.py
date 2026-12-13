"""Typed event schema. Every line of the stream is one JSON envelope."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

EventId = Annotated[str, Field(pattern=r"^e\d{6,}$")]
CallId = Annotated[str, Field(pattern=r"^c\d{6,}$")]
ProposalId = Annotated[str, Field(pattern=r"^p\d{6,}$")]
RequestId = Annotated[str, Field(pattern=r"^a\d{6,}$")]
CheckpointId = Annotated[str, Field(pattern=r"^k\d{6,}$")]
WhisperId = Annotated[str, Field(pattern=r"^w\d{6,}$")]

BeatKind = Literal["decision", "note", "narration"]
Mode = Literal["watch", "steer", "pair"]
ApprovalAction = Literal["allow", "deny", "always_allow"]
PlanStatus = Literal["pending", "active", "done"]
ContextSegment = Literal["sys", "tools", "chat", "files"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BeatPayload(_Strict):
    seq: int = Field(ge=0)
    kind: BeatKind
    text: str
    tokens: int = Field(default=0, ge=0)


class ToolCallPayload(_Strict):
    call_id: CallId
    tool: str
    summary: str
    detail: str = ""
    file: str | None = None


class ToolResultPayload(_Strict):
    call_id: CallId
    ok: bool
    exit_code: int | None = None
    duration_ms: int = Field(ge=0)
    output_excerpt: str = ""
    tokens: int = Field(default=0, ge=0)


class EditHunk(_Strict):
    old: str
    new: str


class EditProposalPayload(_Strict):
    proposal_id: ProposalId
    path: str
    language: str = ""
    hunks: list[EditHunk]
    added: int = Field(ge=0)
    removed: int = Field(ge=0)


class ApprovalRequestPayload(_Strict):
    request_id: RequestId
    tier: Literal[1, 2, 3]
    tool: str
    summary: str
    proposal_id: ProposalId | None = None


class ApprovalResponsePayload(_Strict):
    request_id: RequestId
    action: ApprovalAction


class PlanStep(_Strict):
    id: str
    title: str
    status: PlanStatus
    elapsed_s: float | None = Field(default=None, ge=0)


class PlanUpdatePayload(_Strict):
    steps: list[PlanStep]


class ContextUsagePayload(_Strict):
    tokens: int = Field(ge=0)
    budget: int = Field(gt=0)
    segments: dict[ContextSegment, int]


class CheckpointPayload(_Strict):
    checkpoint_id: CheckpointId
    event_id: EventId
    label: str = ""


class WhisperPayload(_Strict):
    whisper_id: WhisperId
    text: str
    delivered: bool = False
    delivered_at: float | None = None


class ModeChangePayload(_Strict):
    mode: Mode


class _EnvelopeBase(_Strict):
    id: EventId
    session_time: float = Field(ge=0)


class BeatEvent(_EnvelopeBase):
    type: Literal["beat"] = "beat"
    payload: BeatPayload


class ToolCallEvent(_EnvelopeBase):
    type: Literal["tool_call"] = "tool_call"
    payload: ToolCallPayload


class ToolResultEvent(_EnvelopeBase):
    type: Literal["tool_result"] = "tool_result"
    payload: ToolResultPayload


class EditProposalEvent(_EnvelopeBase):
    type: Literal["edit_proposal"] = "edit_proposal"
    payload: EditProposalPayload


class ApprovalRequestEvent(_EnvelopeBase):
    type: Literal["approval_request"] = "approval_request"
    payload: ApprovalRequestPayload


class ApprovalResponseEvent(_EnvelopeBase):
    type: Literal["approval_response"] = "approval_response"
    payload: ApprovalResponsePayload


class PlanUpdateEvent(_EnvelopeBase):
    type: Literal["plan_update"] = "plan_update"
    payload: PlanUpdatePayload


class ContextUsageEvent(_EnvelopeBase):
    type: Literal["context_usage"] = "context_usage"
    payload: ContextUsagePayload


class CheckpointEvent(_EnvelopeBase):
    type: Literal["checkpoint"] = "checkpoint"
    payload: CheckpointPayload


class WhisperEvent(_EnvelopeBase):
    type: Literal["whisper"] = "whisper"
    payload: WhisperPayload


class ModeChangeEvent(_EnvelopeBase):
    type: Literal["mode_change"] = "mode_change"
    payload: ModeChangePayload


AnyEvent = Annotated[
    BeatEvent | ToolCallEvent | ToolResultEvent | EditProposalEvent | ApprovalRequestEvent | ApprovalResponseEvent | PlanUpdateEvent | ContextUsageEvent | CheckpointEvent | WhisperEvent | ModeChangeEvent,
    Field(discriminator="type"),
]

_EVENT_ADAPTER: TypeAdapter[AnyEvent] = TypeAdapter(AnyEvent)

EventType = (
    "beat",
    "tool_call",
    "tool_result",
    "edit_proposal",
    "approval_request",
    "approval_response",
    "plan_update",
    "context_usage",
    "checkpoint",
    "whisper",
    "mode_change",
)


def parse_event(data: str | dict) -> AnyEvent:
    raw = json.loads(data) if isinstance(data, str) else data
    return _EVENT_ADAPTER.validate_python(raw)


def parse_jsonl(text: str) -> list[AnyEvent]:
    events: list[AnyEvent] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            events.append(parse_event(line))
        except Exception as e:
            raise ValueError(f"line {lineno}: {e}") from e
    return events


def encode_event(event: AnyEvent) -> str:
    return json.dumps(event.model_dump(), separators=(",", ":"))


def serialize_jsonl(events: list[AnyEvent]) -> str:
    return "".join(encode_event(e) + "\n" for e in events)


def next_event_id(prev: str | None) -> str:
    n = int(prev[1:]) if prev else 0
    return f"e{n + 1:06d}"

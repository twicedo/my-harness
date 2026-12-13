"""THREAD pane: compressed beats — one line per tool call/decision."""

from __future__ import annotations

from textual.widgets import Static

from ...state import AppState, ThreadEntry
from ..theme import color

MAX_LINES = 200

TOOL_GLYPH = "●"
DECISION_GLYPH = "◆"
NOTE_GLYPH = "·"
NARRATION_GLYPH = "≡"
EDIT_GLYPH = "✎"
WHISPER_GLYPH = "👻"
OK_GLYPH = "✓"
FAIL_GLYPH = "✗"


class ThreadPane(Static, can_focus=True):
    BORDER_TITLE = "THREAD"

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_thread(state)
        self.update(self.last_render)
        self.scroll_end(animate=False)

    def action_toggle_collapse(self) -> None:
        return None


def render_thread(state: AppState, max_lines: int = MAX_LINES) -> str:
    if not state.thread:
        return "[dim]session not started[/dim]"
    lines = [render_entry(e) for e in state.thread[-max_lines:]]
    return "\n".join(lines)


def render_entry(entry: ThreadEntry) -> str:
    ts = f"[dim]{entry.session_time:7.1f}[/dim]"
    if entry.kind == "tool_call":
        return f"{ts}  [{color('tool')}]{TOOL_GLYPH} tool[/{color('tool')}] {entry.text}"
    if entry.kind == "tool_result":
        glyph = OK_GLYPH if entry.ok else FAIL_GLYPH
        style = color("success") if entry.ok else color("error")
        dur = f" {entry.duration_ms / 1000:.1f}s" if entry.duration_ms is not None else ""
        return f"{ts}  [{style}]{glyph}[/{style}] [dim]{entry.text}{dur}[/dim]"
    if entry.kind == "decision":
        return f"{ts}  [{color('caution')}]{DECISION_GLYPH} decision[/{color('caution')}] {entry.text}"
    if entry.kind == "note":
        return f"{ts}  [{color('system')}]{NOTE_GLYPH}[/{color('system')}] {entry.text}"
    if entry.kind == "narration":
        return f"{ts}  [dim]{NARRATION_GLYPH} {entry.text}[/dim]"
    if entry.kind == "edit":
        return f"{ts}  [{color('accent')}]{EDIT_GLYPH} edit[/{color('accent')}] {entry.text}"
    if entry.kind == "approval_request":
        return f"{ts}  [{color('caution')}]? approval[/{color('caution')}] {entry.text}"
    if entry.kind == "approval":
        return f"{ts}  [dim]{entry.text}[/dim]"
    if entry.kind in ("whisper", "whisper_delivered"):
        return f"{ts}  {WHISPER_GLYPH} [italic]{entry.text}[/italic]"
    return f"{ts}  {entry.text}"

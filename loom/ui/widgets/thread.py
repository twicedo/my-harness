"""THREAD pane: compressed beats — one line per tool call/decision."""

from __future__ import annotations

from rich.markup import escape

from ...state import AppState, ThreadEntry
from ..theme import color
from .safe import SafeStatic

MAX_LINES = 200

NarrationDensity = str  # "silent" | "beats" | "full"
DENSITY_ORDER = ("full", "beats", "silent")
DENSITY_LABEL = {"full": "≡ full", "beats": "≡ beats", "silent": "≡ silent"}
HIDDEN_IN_BEATS = {"narration"}
HIDDEN_IN_SILENT = {"narration", "note", "decision"}

TOOL_GLYPH = "●"
DECISION_GLYPH = "◆"
NOTE_GLYPH = "·"
NARRATION_GLYPH = "≡"
EDIT_GLYPH = "✎"
WHISPER_GLYPH = "👻"
OK_GLYPH = "✓"
FAIL_GLYPH = "✗"


class ThreadPane(SafeStatic, can_focus=True):
    BORDER_TITLE = "THREAD"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.density: NarrationDensity = "full"

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_thread(state, density=self.density)
        self.safe_update(self.last_render)
        self.scroll_end(animate=False)

    def cycle_density(self) -> NarrationDensity:
        idx = DENSITY_ORDER.index(self.density)
        self.density = DENSITY_ORDER[(idx + 1) % len(DENSITY_ORDER)]
        self.border_title = f"THREAD · {DENSITY_LABEL[self.density]}"
        return self.density


def _visible(entry: ThreadEntry, density: NarrationDensity) -> bool:
    if density == "full":
        return True
    if density == "beats":
        return entry.kind not in HIDDEN_IN_BEATS
    return entry.kind not in HIDDEN_IN_SILENT


def render_thread(state: AppState, max_lines: int = MAX_LINES, density: NarrationDensity = "full") -> str:
    if not state.thread:
        return "[dim]session not started[/dim]"
    visible = [e for e in state.thread if _visible(e, density)][-max_lines:]
    if not visible:
        return "[dim](narration suppressed)[/dim]"
    lines = [render_entry(e) for e in visible]
    return "\n".join(lines)


def render_entry(entry: ThreadEntry) -> str:
    ts = f"[dim]{entry.session_time:7.1f}[/dim]"
    text = escape(entry.text)
    if entry.kind == "tool_call":
        return f"{ts}  [{color('tool')}]{TOOL_GLYPH} tool[/{color('tool')}] {text}"
    if entry.kind == "tool_result":
        glyph = OK_GLYPH if entry.ok else FAIL_GLYPH
        style = color("success") if entry.ok else color("error")
        dur = f" {entry.duration_ms / 1000:.1f}s" if entry.duration_ms is not None else ""
        return f"{ts}  [{style}]{glyph}[/{style}] [dim]{text}{dur}[/dim]"
    if entry.kind == "decision":
        return f"{ts}  [{color('caution')}]{DECISION_GLYPH} decision[/{color('caution')}] {text}"
    if entry.kind == "note":
        return f"{ts}  [{color('system')}]{NOTE_GLYPH}[/{color('system')}] {text}"
    if entry.kind == "narration":
        return f"{ts}  [dim]{NARRATION_GLYPH} {text}[/dim]"
    if entry.kind == "edit":
        return f"{ts}  [{color('accent')}]{EDIT_GLYPH} edit[/{color('accent')}] {text}"
    if entry.kind == "approval_request":
        return f"{ts}  [{color('caution')}]? approval[/{color('caution')}] {text}"
    if entry.kind == "approval":
        return f"{ts}  [dim]{text}[/dim]"
    if entry.kind in ("whisper", "whisper_delivered"):
        return f"{ts}  {WHISPER_GLYPH} [italic]{text}[/italic]"
    return f"{ts}  {text}"

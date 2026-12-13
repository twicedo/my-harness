"""QUEUE pane: pending approvals rail (T1/T2 non-blocking)."""

from __future__ import annotations

from textual.widgets import Static

from ...state import AppState
from ..theme import color

HINT = "y allow · n deny · a always-allow · v view"


class QueuePane(Static, can_focus=True):
    BORDER_TITLE = "QUEUE"

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_queue(state)
        self.update(self.last_render)


def render_queue(state: AppState) -> str:
    items = list(state.queue)
    if state.pending_modal is not None:
        items = [state.pending_modal, *items]
    if not items:
        return "[dim]no pending approvals[/dim]"
    lines = []
    for req in items:
        badge = f"T{req.tier}"
        style = color("caution") if req.tier < 3 else color("error")
        lines.append(f"[{style}]▸ {req.tool}({req.summary}) [{badge}][/{style}]")
    lines.append(f"[dim]{HINT}[/dim]")
    return "\n".join(lines)

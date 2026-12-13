"""QUEUE pane: pending approvals rail (T1/T2 non-blocking)."""

from __future__ import annotations

from rich.markup import escape

from ...state import AppState
from ..theme import color
from .safe import SafeStatic

HINT = "y allow · n deny · a always-allow · v view"


class QueuePane(SafeStatic, can_focus=True):
    BORDER_TITLE = "QUEUE"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.expanded = False

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_queue(state, expanded=self.expanded)
        self.safe_update(self.last_render)

    def toggle_expanded(self) -> None:
        self.expanded = not self.expanded


def render_queue(state: AppState, expanded: bool = False) -> str:
    items = list(state.queue)
    if state.pending_modal is not None:
        items = [state.pending_modal, *items]
    if not items:
        return "[dim]no pending approvals[/dim]"
    lines = []
    for i, req in enumerate(items):
        badge = f"T{req.tier}"
        style = color("caution") if req.tier < 3 else color("error")
        marker = "▸" if i == 0 else " "
        summary = escape(req.summary)
        lines.append(f"[{style}]{marker} {escape(req.tool)}({summary}) [{badge}][/{style}]")
        if expanded:
            lines.append(
                f"  [dim]request {escape(req.request_id)} · "
                + (f"proposal {escape(req.proposal_id)}" if req.proposal_id else "no proposal")
                + "[/dim]"
            )
    lines.append(f"[dim]{HINT}[/dim]")
    return "\n".join(lines)

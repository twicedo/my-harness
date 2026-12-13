"""LATTICE pane: live plan tree."""

from __future__ import annotations

from rich.markup import escape

from ...state import AppState
from ..theme import color
from .safe import SafeStatic

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class LatticePane(SafeStatic, can_focus=True):
    BORDER_TITLE = "LATTICE"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.frame = 0

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_lattice(state, self.frame)
        self.safe_update(self.last_render)


def render_lattice(state: AppState, frame: int = 0) -> str:
    if not state.plan:
        return "[dim]no plan yet[/dim]"
    lines = []
    for step in state.plan:
        if step.status == "done":
            glyph, style = "✓", color("success")
        elif step.status == "active":
            glyph, style = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)], color("tool")
        else:
            glyph, style = "○", color("system")
        elapsed = ""
        if step.status != "pending" and step.elapsed_s is not None:
            elapsed = f"{step.elapsed_s:.0f}s"
        title = escape(step.title)
        if step.status == "pending":
            title = f"[dim]{title}[/dim]"
        lines.append(f"[{style}]{glyph}[/{style}] {title} [dim]{elapsed:>6}[/dim]")
    return "\n".join(lines)

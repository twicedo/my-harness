"""FOCUS pane: the file the agent is touching + ghost edit preview."""

from __future__ import annotations

from rich.markup import escape

from ...state import AppState
from .safe import SafeStatic


class FocusPane(SafeStatic, can_focus=True):
    BORDER_TITLE = "FOCUS"

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_focus(state)
        self.safe_update(self.last_render)


def render_focus(state: AppState) -> str:
    if state.focus_path is None:
        return "[dim]no file in attention — agent idle[/dim]"
    marker = "[yellow]● modified[/yellow]" if state.focus_modified else "[dim]○ unmodified[/dim]"
    lines = [f"[bold]{escape(state.focus_path)}[/bold]  {marker}"]
    ghost = state.ghost
    if ghost is not None:
        lines.append("")
        lines.append("[dim]┄┄ proposed edit (ghost) — y apply · n reject ┄┄[/dim]")
        for hunk in ghost.hunks:
            for old in hunk.old.splitlines():
                lines.append(f"[red]- {escape(old)}[/red]")
            for new in hunk.new.splitlines():
                lines.append(f"[green]+ {escape(new)}[/green]")
        lines.append(
            f"[dim]┄┄ {escape(ghost.path)} · +{ghost.added} −{ghost.removed} ┄┄[/dim]"
        )
    elif state.focus_modified:
        lines.append(f"[dim]last change: +{state.added} −{state.removed} this session[/dim]")
    return "\n".join(lines)

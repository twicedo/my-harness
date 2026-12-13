"""Esc-Esc timeline scrubber: walk checkpoints, b forks from one."""

from __future__ import annotations

from typing import ClassVar

from rich.markup import escape
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Footer, Static

from ...state import AppState


class ScrubberScreen(ModalScreen[str | None]):
    BINDINGS: ClassVar = [
        ("b", "fork", "fork here"),
        ("escape", "close", "close"),
        ("q", "close", "close"),
    ]
    CSS = """
    ScrubberScreen { align: center middle; }
    #scrub-box {
        width: 80; height: auto; max-height: 80%;
        border: round $accent; background: $surface; padding: 1 2;
    }
    #scrub-list { height: auto; max-height: 70%; }
    .cursor { background: $accent; }
    """

    def __init__(self, state: AppState) -> None:
        super().__init__()
        self._state = state
        self._index = max(0, len(state.checkpoints) - 1)

    def compose(self) -> ComposeResult:
        with Static(id="scrub-box"):
            yield Static(id="scrub-list")
            yield Static(id="scrub-help")
        yield Footer()

    def on_mount(self) -> None:
        self._paint()

    def _paint(self) -> None:
        cps = self._state.checkpoints
        lines = []
        for i, cp in enumerate(cps):
            cursor = "▸" if i == self._index else " "
            cursor_style = "bold reverse" if i == self._index else "dim"
            label = escape(cp.label) or "(checkpoint)"
            forks = [
                f for f in self._state.forks if f["checkpoint_id"] == cp.checkpoint_id
            ]
            fork_note = f"  ⇂ {len(forks)} fork(s)" if forks else ""
            lines.append(
                f"[{cursor_style}]{cursor} {cp.checkpoint_id} · {label}{fork_note}[/{cursor_style}]"
            )
        if not cps:
            lines.append("[dim]no checkpoints yet[/dim]")
        self.query_one("#scrub-list", Static).update("\n".join(lines))
        self.query_one("#scrub-help", Static).update(
            "[dim]↑/↓ move · b fork from here · Esc close[/dim]"
        )

    def key_up(self) -> None:
        self._index = max(0, self._index - 1)
        self._paint()

    def key_down(self) -> None:
        self._index = min(len(self._state.checkpoints) - 1, self._index + 1)
        self._paint()

    def action_fork(self) -> None:
        cps = self._state.checkpoints
        if cps:
            self.dismiss(cps[self._index].checkpoint_id)

    def action_close(self) -> None:
        self.dismiss(None)

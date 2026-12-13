"""d: the change ledger — every approved file change as one diff view."""

from __future__ import annotations

from typing import ClassVar

from rich.markup import escape
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Footer, Static

from ...state import AppState


class LedgerScreen(ModalScreen[None]):
    BINDINGS: ClassVar = [
        ("escape", "close", "close"),
        ("d", "close", "close"),
        ("q", "close", "close"),
    ]
    CSS = """
    LedgerScreen { align: center middle; }
    #ledger-box {
        width: 90; height: auto; max-height: 80%;
        border: round $accent; background: $surface; padding: 1 2;
    }
    """

    def __init__(self, state: AppState) -> None:
        super().__init__()
        self._state = state

    def compose(self) -> ComposeResult:
        with Static(id="ledger-box"):
            yield Static(render_ledger(self._state), id="ledger-text")
        yield Footer()

    def action_close(self) -> None:
        self.dismiss(None)


def render_ledger(state: AppState) -> str:
    lines = [f"[bold]session diff[/bold] — +{state.added} −{state.removed} total", ""]
    if not state.ledger:
        lines.append("[dim]no approved file changes yet[/dim]")
    totals: dict[str, tuple[int, int]] = {}
    for entry in state.ledger:
        added, removed = totals.get(entry["path"], (0, 0))
        totals[entry["path"]] = (added + entry["added"], removed + entry["removed"])
    for path, (added, removed) in totals.items():
        lines.append(f"[green]+{added}[/green] [red]−{removed}[/red]  {escape(path)}")
    lines.append("")
    lines.append(
        f"[dim]{len(state.ledger)} approved change(s) · "
        f"{len(state.checkpoints)} checkpoints · Esc close[/dim]"
    )
    return "\n".join(lines)

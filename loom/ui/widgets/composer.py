"""Composer: input when idle, whisper when running (w opens it)."""

from __future__ import annotations

from textual.containers import Horizontal
from textual.widgets import Input, Static

HINT_IDLE = "idle — text goes to the agent as a new instruction"
HINT_RUNNING = "agent running — text queues as a whisper 👻"


class Composer(Horizontal, can_focus=False):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.display = False

    def compose(self):
        yield Static("[dim]✎[/dim]", id="composer-glyph")
        yield Input(placeholder="type… Enter sends · Esc cancels", id="composer-input")
        yield Static(f"[dim]{HINT_RUNNING}[/dim]", id="composer-hint")

    @property
    def input(self) -> Input:
        return self.query_one("#composer-input", Input)

    def open(self, running: bool) -> None:
        self.display = True
        self.query_one("#composer-hint", Static).update(
            f"[dim]{HINT_RUNNING if running else HINT_IDLE}[/dim]"
        )
        self.input.focus()

    def close(self) -> None:
        self.display = False
        self.input.value = ""

    @property
    def text(self) -> str:
        return self.input.value.strip()

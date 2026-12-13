"""LoomApp: one-screen cockpit driven by an AgentDriver event stream."""

from __future__ import annotations

import asyncio
import time
from typing import ClassVar

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid

from ..driver.base import AgentDriver
from ..state import AppState, replay
from .theme import MIN_CHAT_ONLY, MIN_SINGLE_COLUMN
from .widgets.focus import FocusPane
from .widgets.lattice import LatticePane
from .widgets.queue import QueuePane
from .widgets.status import StatusBar
from .widgets.thread import ThreadPane

TICK_S = 0.2


class LoomApp(App):
    TITLE = "LOOM"
    CSS = """
    #grid {
        grid-size: 2 3;
        grid-columns: 2fr 1fr;
        grid-rows: 1fr 1fr 1.4fr;
        height: 1fr;
    }
    #focus { row-span: 2; }
    #thread { column-span: 2; }
    #status { height: 1; }
    FocusPane, LatticePane, QueuePane, ThreadPane {
        border: round $panel;
        border-title-align: left;
        padding: 0 1;
    }
    FocusPane:focus, LatticePane:focus, QueuePane:focus, ThreadPane:focus {
        border: round $accent;
    }
    """

    BINDINGS: ClassVar = [
        Binding("tab", "focus_next", show=False),
        Binding("shift+tab", "focus_previous", show=False),
        Binding("q", "quit", "quit"),
        Binding("ctrl+c", "quit", show=False),
    ]

    def __init__(self, driver: AgentDriver) -> None:
        super().__init__()
        self.driver = driver
        self.state = AppState()
        self.finished = asyncio.Event()
        self._spinner_frame = 0

    def compose(self) -> ComposeResult:
        with Grid(id="grid"):
            yield FocusPane(id="focus")
            yield LatticePane(id="lattice")
            yield QueuePane(id="queue")
            yield ThreadPane(id="thread")
        yield StatusBar(id="status")

    def on_mount(self) -> None:
        self.set_interval(TICK_S, self._tick)
        self._refresh_all()
        self._pump()

    @work(exclusive=True)
    async def _pump(self) -> None:
        try:
            async for event in self.driver.events():
                if event is None:
                    break
                self.state = replay([event], self.state)
                self._last_event_wall = time.monotonic()
                self._refresh_all()
        finally:
            self.finished.set()
            self._refresh_all()

    def _tick(self) -> None:
        self._spinner_frame += 1
        self.query_one(LatticePane).frame = self._spinner_frame
        status = self.query_one(StatusBar)
        status.frame = self._spinner_frame
        status.finished = self.finished.is_set()
        status.last_event_wall = getattr(self, "_last_event_wall", None)
        status.show(self.state)
        self.query_one(LatticePane).show(self.state)

    def _refresh_all(self) -> None:
        status = self.query_one(StatusBar)
        status.finished = self.finished.is_set()
        status.last_event_wall = getattr(self, "_last_event_wall", None)
        for widget in self.query("FocusPane, LatticePane, QueuePane, ThreadPane, StatusBar"):
            widget.show(self.state)

    def layout_mode(self, width: int) -> str:
        if width < MIN_CHAT_ONLY:
            return "chat"
        if width < MIN_SINGLE_COLUMN:
            return "single"
        return "full"

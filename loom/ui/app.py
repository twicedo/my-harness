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
from ..events import ApprovalAction, ApprovalResponseEvent, ApprovalResponsePayload, next_event_id
from ..state import AppState, replay
from .theme import MIN_CHAT_ONLY, MIN_SINGLE_COLUMN
from .widgets.focus import FocusPane
from .widgets.lattice import LatticePane
from .widgets.modal import ApprovalModal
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
        Binding("y", "approve", "allow"),
        Binding("n", "deny", "deny"),
        Binding("a", "always_allow", "always allow"),
        Binding("v", "view_queue", "view"),
        Binding("escape", "interrupt", "interrupt"),
        Binding("q", "quit", "quit"),
        Binding("ctrl+c", "quit", show=False),
    ]

    def __init__(self, driver: AgentDriver) -> None:
        super().__init__()
        self.driver = driver
        self.state = AppState()
        self.finished = asyncio.Event()
        self._spinner_frame = 0
        self._last_event_wall: float | None = None
        self._pause_gate = asyncio.Event()
        self._pause_gate.set()
        self._modal_open = False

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
                await self._pause_gate.wait()
                self.state = replay([event], self.state)
                self._last_event_wall = time.monotonic()
                self._refresh_all()
        finally:
            self.finished.set()
            self._refresh_all()

    def _tick(self) -> None:
        if not self.is_running:
            return
        self._spinner_frame += 1
        status = self.query_one(StatusBar)
        status.frame = self._spinner_frame
        status.finished = self.finished.is_set()
        status.paused = not self._pause_gate.is_set()
        status.last_event_wall = self._last_event_wall
        status.show(self.state)
        lattice = self.query_one(LatticePane)
        lattice.frame = self._spinner_frame
        lattice.show(self.state)

    def _refresh_all(self) -> None:
        if not self.is_running:
            return
        status = self.query_one(StatusBar)
        status.finished = self.finished.is_set()
        status.paused = not self._pause_gate.is_set()
        status.last_event_wall = self._last_event_wall
        for widget in self.query("FocusPane, LatticePane, QueuePane, ThreadPane, StatusBar"):
            widget.show(self.state)
        self._maybe_push_modal()

    def _maybe_push_modal(self) -> None:
        if self.state.pending_modal is None or self._modal_open:
            return
        if isinstance(self.screen, ApprovalModal):
            return
        self._modal_open = True
        self.push_screen(ApprovalModal(self.state.pending_modal), self._on_modal_answer)

    def _on_modal_answer(self, action: str | None) -> None:
        self._modal_open = False
        if action and self.state.pending_modal is not None:
            rid = self.state.pending_modal.request_id
            self.run_worker(self.respond(rid, action), exclusive=False)

    @property
    def paused(self) -> bool:
        return not self._pause_gate.is_set()

    def action_interrupt(self) -> None:
        if self._pause_gate.is_set():
            self._pause_gate.clear()
        else:
            self._pause_gate.set()
        self._refresh_all()

    async def respond(self, request_id: str, action: ApprovalAction) -> None:
        await self.driver.submit_approval(request_id, action)
        event = ApprovalResponseEvent(
            id=next_event_id(self.state.last_event_id),
            session_time=self.state.session_time,
            payload=ApprovalResponsePayload(request_id=request_id, action=action),
        )
        self.state = replay([event], self.state)
        self._refresh_all()

    def _pending_request_id(self) -> str | None:
        if self.state.ghost_request_id is not None:
            return self.state.ghost_request_id
        if self.state.queue:
            return self.state.queue[0].request_id
        return None

    def action_approve(self) -> None:
        rid = self._pending_request_id()
        if rid is not None:
            self.run_worker(self.respond(rid, "allow"), exclusive=False)

    def action_deny(self) -> None:
        rid = self._pending_request_id()
        if rid is not None:
            self.run_worker(self.respond(rid, "deny"), exclusive=False)

    def action_always_allow(self) -> None:
        rid = self._pending_request_id()
        if rid is not None:
            self.run_worker(self.respond(rid, "always_allow"), exclusive=False)

    def action_view_queue(self) -> None:
        self.query_one(QueuePane).toggle_expanded()
        self.query_one(QueuePane).show(self.state)

    def layout_mode(self, width: int) -> str:
        if width < MIN_CHAT_ONLY:
            return "chat"
        if width < MIN_SINGLE_COLUMN:
            return "single"
        return "full"

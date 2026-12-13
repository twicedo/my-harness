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
from ..events import (
    ApprovalAction,
    ApprovalResponseEvent,
    ApprovalResponsePayload,
    ModeChangeEvent,
    ModeChangePayload,
    WhisperEvent,
    WhisperPayload,
    next_event_id,
)
from ..state import AppState, fork_from, replay
from .theme import MIN_CHAT_ONLY, MIN_SINGLE_COLUMN
from .widgets.composer import Composer
from .widgets.focus import FocusPane
from .widgets.lattice import LatticePane
from .widgets.ledger import LedgerScreen
from .widgets.modal import ApprovalModal
from .widgets.queue import QueuePane
from .widgets.scrubber import ScrubberScreen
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
    #composer { height: 1; display: none; }
    #grid.layout-single { grid-size: 1 2; grid-columns: 1fr; grid-rows: 1fr 1.4fr; }
    #grid.layout-single #lattice, #grid.layout-single #queue { display: none; }
    #grid.layout-single #focus { row-span: 1; }
    #grid.layout-single #thread { column-span: 1; }
    #grid.layout-chat { grid-size: 1 1; }
    #grid.layout-chat #focus, #grid.layout-chat #lattice, #grid.layout-chat #queue {
        display: none;
    }
    #grid.layout-chat #thread { column-span: 1; }
    #composer.glyph { width: 2; }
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
        Binding("p", "pause", "pause"),
        Binding("w", "whisper", "whisper"),
        Binding("d", "ledger", "ledger"),
        Binding("u", "undo", "undo"),
        Binding("1", "mode('watch')", "watch"),
        Binding("2", "mode('steer')", "steer"),
        Binding("3", "mode('pair')", "pair"),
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
        self._last_escape = 0.0

    def compose(self) -> ComposeResult:
        with Grid(id="grid"):
            yield FocusPane(id="focus")
            yield LatticePane(id="lattice")
            yield QueuePane(id="queue")
            yield ThreadPane(id="thread")
        yield Composer(id="composer")
        yield StatusBar(id="status")

    def on_mount(self) -> None:
        self.set_interval(TICK_S, self._tick)
        self._refresh_all()
        self._pump()

    def on_resize(self, event) -> None:
        self._apply_layout(event.size.width)

    def _apply_layout(self, width: int) -> None:
        grid = self.query_one("#grid")
        mode = self.layout_mode(width)
        grid.set_class(mode == "single", "layout-single")
        grid.set_class(mode == "chat", "layout-chat")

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
        except Exception as e:  # noqa: BLE001 — last-resort guard: a broken driver must not kill the TUI
            self.notify(f"driver error: {e}", title="DRIVER", severity="error", timeout=15)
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
        composer = self.query_one(Composer)
        if composer.display:
            composer.close()
            self.set_focus(None)
            return
        now = time.monotonic()
        if now - self._last_escape < 0.5:
            self._last_escape = 0.0
            self.push_screen(ScrubberScreen(self.state), self._on_fork)
            return
        self._last_escape = now

    def action_pause(self) -> None:
        if self._pause_gate.is_set():
            self._pause_gate.clear()
            self.notify("paused — events are held; press p to resume", title="PAUSE", severity="warning", timeout=10)
        else:
            self._pause_gate.set()
            self.notify("resumed", title="PAUSE", timeout=3)
        self._refresh_all()

    def _on_fork(self, checkpoint_id: str | None) -> None:
        if checkpoint_id:
            self.state = fork_from(self.state, checkpoint_id)
            self.notify(f"forked from {checkpoint_id}", title="FORK")
            self._refresh_all()

    def on_input_submitted(self, event) -> None:
        from textual.widgets import Input

        if isinstance(event, Input.Submitted):
            self.run_worker(self._submit_composer(), exclusive=False)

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

    def _approval_pending(self) -> bool:
        return self.state.ghost is not None or bool(self.state.queue) or self.state.pending_modal is not None

    def action_approve(self) -> None:
        rid = self._pending_request_id()
        if rid is not None:
            self.run_worker(self.respond(rid, "allow"), exclusive=False)

    def action_deny(self) -> None:
        if not self._approval_pending():
            density = self.query_one(ThreadPane).cycle_density()
            self.query_one(ThreadPane).show(self.state)
            self.notify(f"narration: {density}", title="DENSITY")
            return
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

    def action_whisper(self) -> None:
        composer = self.query_one(Composer)
        composer.open(running=not self.finished.is_set())

    async def _submit_composer(self) -> None:
        composer = self.query_one(Composer)
        text = composer.text
        composer.close()
        if not text:
            return
        await self.driver.whisper(text)
        event_id = next_event_id(self.state.last_event_id)
        event = WhisperEvent(
            id=event_id,
            session_time=self.state.session_time,
            payload=WhisperPayload(whisper_id=f"w{int(event_id[1:]):06d}", text=text),
        )
        self.state = replay([event], self.state)
        self._refresh_all()

    def action_ledger(self) -> None:
        self.push_screen(LedgerScreen(self.state))

    def action_undo(self) -> None:
        from ..state import undo_last

        if self.state.ledger:
            self.state = undo_last(self.state)
            self._refresh_all()

    def action_mode(self, mode: str) -> None:
        event = ModeChangeEvent(
            id=next_event_id(self.state.last_event_id),
            session_time=self.state.session_time,
            payload=ModeChangePayload(mode=mode),
        )
        self.state = replay([event], self.state)
        self.run_worker(self.driver.set_mode(mode), exclusive=False)
        self._refresh_all()

    def layout_mode(self, width: int) -> str:
        if width < MIN_CHAT_ONLY:
            return "chat"
        if width < MIN_SINGLE_COLUMN:
            return "single"
        return "full"

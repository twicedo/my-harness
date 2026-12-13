import asyncio

from loom.driver.fake import FakeAgent
from loom.state import AppState, replay
from loom.ui.app import LoomApp
from loom.ui.theme import MIN_CHAT_ONLY, MIN_SINGLE_COLUMN
from loom.ui.widgets.focus import render_focus
from loom.ui.widgets.lattice import render_lattice
from loom.ui.widgets.queue import render_queue
from loom.ui.widgets.status import render_sparkline, render_status
from loom.ui.widgets.thread import render_thread

DEMO = "loom/sessions/demo_session.jsonl"


def played_state() -> AppState:
    async def collect() -> AppState:
        agent = FakeAgent(DEMO, speed=100000)
        state = AppState()
        async for event in agent.events():
            if event is None:
                break
            state = replay([event], state)
        return state

    return asyncio.run(collect())


async def test_main_screen_renders_four_zones_and_status():
    app = LoomApp(FakeAgent(DEMO, speed=100000))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=15)
        await pilot.pause()
        assert "src/token.ts" in app.query_one("#focus").last_render
        lattice = app.query_one("#lattice").last_render
        assert "✓" in lattice and "reproduce failure" in lattice
        thread = app.query_one("#thread").last_render
        assert "npm test" in thread and "👻" in thread
        status = app.query_one("#status").last_render
        assert "STEER" in status and "+1" in status and "−1" in status
        assert app.state.added == 1


def test_renderers_handle_empty_state():
    s = AppState()
    assert "idle" in render_focus(s)
    assert "no plan yet" in render_lattice(s)
    assert "no pending approvals" in render_queue(s)
    assert "not started" in render_thread(s)
    assert "WATCH" in render_status(s)


def test_renderers_show_meaning_with_glyphs_not_only_color():
    s = played_state()
    assert "✗" in render_thread(s) or "✓" in render_thread(s)
    assert "✓" in render_lattice(s)
    assert render_sparkline(s.token_history).endswith("tok")
    assert "ctx" in render_status(s)


def test_layout_mode_thresholds():
    app = LoomApp(FakeAgent(DEMO, speed=100000))
    assert app.layout_mode(MIN_SINGLE_COLUMN) == "full"
    assert app.layout_mode(MIN_SINGLE_COLUMN - 1) == "single"
    assert app.layout_mode(MIN_CHAT_ONLY - 1) == "chat"

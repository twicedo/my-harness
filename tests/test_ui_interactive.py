import asyncio
import json
from pathlib import Path

from loom.driver.fake import FakeAgent
from loom.ui.app import LoomApp


def ev(i, t, payload, time=0.0):
    return {"id": f"e{i:06d}", "session_time": time, "type": t, "payload": payload}


GHOST_SESSION = [
    ev(1, "tool_call", {"call_id": "c000001", "tool": "Read", "summary": "f.ts", "file": "f.ts"}),
    ev(2, "edit_proposal", {"proposal_id": "p000001", "path": "f.ts", "hunks": [{"old": "a", "new": "b"}], "added": 1, "removed": 1}, 1),
    ev(3, "approval_request", {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "f.ts", "proposal_id": "p000001"}, 2),
]


def write_session(tmp_path: Path, events: list[dict]) -> str:
    p = tmp_path / "s.jsonl"
    p.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return str(p)


async def test_whisper_via_composer(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await pilot.press("w")
        await pilot.pause()
        composer = app.query_one("#composer")
        assert composer.display is True
        await pilot.press("h", "i")
        await pilot.press("enter")
        await pilot.pause()
        await asyncio.sleep(0.1)
        await pilot.pause()
        assert composer.display is False
        assert any(w.text == "hi" for w in app.state.whispers)
        assert "👻" in app.query_one("#thread").last_render


async def test_mode_keys_change_dial(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await pilot.press("3")
        await pilot.pause()
        assert app.state.mode == "pair"
        assert "PAIR" in app.query_one("#status").last_render
        await pilot.press("1")
        await pilot.pause()
        assert app.state.mode == "watch"


async def test_n_cycles_narration_density_when_nothing_pending(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        thread = app.query_one("#thread")
        await pilot.press("y")
        await pilot.pause()
        await pilot.press("n")
        await pilot.pause()
        assert thread.density == "beats"
        await pilot.press("n")
        await pilot.pause()
        assert thread.density == "silent"
        await pilot.press("n")
        await pilot.pause()
        assert thread.density == "full"


async def test_undo_reverts_last_ledger_entry(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await pilot.press("y")
        await pilot.pause()
        assert app.state.added == 1
        await pilot.press("u")
        await pilot.pause()
        assert app.state.added == 0 and app.state.ledger == []


async def test_d_opens_ledger_screen(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await pilot.press("y")
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()
        from loom.ui.widgets.ledger import LedgerScreen, render_ledger

        assert isinstance(app.screen, LedgerScreen)
        assert "+1" in render_ledger(app.state)
        assert "f.ts" in render_ledger(app.state)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, LedgerScreen)


async def test_responsive_layout_classes(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        grid = app.query_one("#grid")
        assert not grid.has_class("layout-single")
        await pilot.resize_terminal(80, 30)
        await pilot.pause()
        assert grid.has_class("layout-single")
        assert app.layout_mode(80) == "single"
        await pilot.resize_terminal(50, 24)
        await pilot.pause()
        assert grid.has_class("layout-chat")
        await pilot.resize_terminal(120, 40)
        await pilot.pause()
        assert not grid.has_class("layout-single")
        assert not grid.has_class("layout-chat")

import asyncio
import json
from pathlib import Path

from loom.driver.fake import FakeAgent
from loom.ui.app import LoomApp
from loom.ui.widgets.modal import ApprovalModal
from loom.ui.widgets.queue import render_queue


def write_session(tmp_path: Path, events: list[dict]) -> str:
    p = tmp_path / "session.jsonl"
    p.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return str(p)


def ev(i, t, payload, time=0.0):
    return {"id": f"e{i:06d}", "session_time": time, "type": t, "payload": payload}

GHOST_SESSION = [
    ev(1, "tool_call", {"call_id": "c000001", "tool": "Read", "summary": "f.ts", "file": "f.ts"}),
    ev(2, "edit_proposal", {"proposal_id": "p000001", "path": "f.ts", "hunks": [{"old": "a", "new": "b"}], "added": 1, "removed": 1}, 1),
    ev(3, "approval_request", {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "f.ts", "proposal_id": "p000001"}, 2),
]

QUEUE_SESSION = [
    ev(1, "approval_request", {"request_id": "a000001", "tier": 1, "tool": "Bash", "summary": "npm test"}),
]

T3_SESSION = [
    ev(1, "approval_request", {"request_id": "a000001", "tier": 3, "tool": "Bash", "summary": "rm -rf node_modules"}),
]


async def test_y_applies_ghost(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        assert app.state.ghost is not None
        assert app.state.added == 0
        await pilot.press("y")
        await pilot.pause()
        assert app.state.ghost is None
        assert app.state.added == 1 and app.state.removed == 1
        assert app.state.ledger[0]["path"] == "f.ts"


async def test_n_rejects_ghost(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await pilot.press("n")
        await pilot.pause()
        assert app.state.ghost is None
        assert app.state.ledger == []


async def test_a_always_allow_records_pattern(tmp_path):
    session = write_session(tmp_path, QUEUE_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        assert len(app.state.queue) == 1
        await pilot.press("a")
        await pilot.pause()
        assert app.state.queue == []
        assert "Bash" in app.state.always_allow


async def test_t3_opens_modal_and_blocks(tmp_path):
    session = write_session(tmp_path, T3_SESSION)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await asyncio.sleep(0.2)
        await pilot.pause()
        assert isinstance(app.screen, ApprovalModal)
        await pilot.press("n")
        await pilot.pause()
        await asyncio.sleep(0.2)
        await pilot.pause()
        assert app.state.pending_modal is None
        assert not isinstance(app.screen, ApprovalModal)


async def test_p_pauses_and_resumes(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=1000))
    async with app.run_test() as pilot:
        await pilot.press("p")
        await pilot.pause()
        assert app.paused is True
        assert app.query_one("#status").last_render.count("paused") >= 1
        await pilot.press("p")
        await pilot.pause()
        assert app.paused is False


async def test_escape_no_longer_pauses(tmp_path):
    session = write_session(tmp_path, GHOST_SESSION)
    app = LoomApp(FakeAgent(session, speed=1000))
    async with app.run_test() as pilot:
        await pilot.press("escape")
        await pilot.pause()
        assert app.paused is False


async def test_double_escape_opens_scrubber_and_fork(tmp_path):
    demo = Path(__file__).parents[1] / "loom" / "sessions" / "demo_session.jsonl"
    app = LoomApp(FakeAgent(str(demo), speed=100000))
    async with app.run_test() as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        assert len(app.state.checkpoints) >= 2
        await pilot.press("escape")
        await pilot.press("escape")
        await pilot.pause()
        from loom.ui.widgets.scrubber import ScrubberScreen

        assert isinstance(app.screen, ScrubberScreen)
        await pilot.press("up")
        await pilot.press("b")
        await pilot.pause()
        assert not isinstance(app.screen, ScrubberScreen)
        assert len(app.state.forks) == 1


def test_v_toggles_queue_detail():
    from loom.events import parse_event
    from loom.state import AppState, replay

    s = replay([parse_event(QUEUE_SESSION[0])], AppState())
    collapsed = render_queue(s, expanded=False)
    expanded = render_queue(s, expanded=True)
    assert "request a000001" not in collapsed
    assert "request a000001" in expanded

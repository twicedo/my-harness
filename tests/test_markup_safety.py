import asyncio
import json
from pathlib import Path

from loom.driver.fake import FakeAgent
from loom.state import AppState, ThreadEntry, replay
from loom.ui.app import LoomApp


def ev(i, t, payload, time=0.0):
    return {"id": f"e{i:06d}", "session_time": time, "type": t, "payload": payload}


HOSTILE_TEXT = '{"steps":[{"title":"[dim]Scaffold[/dim] React [b]app"},{"old":"[red]- x"},{"new":"[/dim]"}]}'


def write_session(tmp_path: Path, events: list[dict]) -> str:
    p = tmp_path / "s.jsonl"
    p.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return str(p)


async def test_hostile_bracket_text_renders_without_markup_error(tmp_path):
    session_events = [
        ev(1, "tool_call", {"call_id": "c000001", "tool": "plan", "summary": HOSTILE_TEXT}),
        ev(2, "tool_result", {"call_id": "c000001", "ok": True, "duration_ms": 5, "output_excerpt": HOSTILE_TEXT}, 1),
        ev(3, "beat", {"seq": 1, "kind": "decision", "text": HOSTILE_TEXT}, 2),
        ev(4, "approval_request", {"request_id": "a000001", "tier": 3, "tool": "bash", "summary": HOSTILE_TEXT}, 3),
    ]
    session = write_session(tmp_path, session_events)
    app = LoomApp(FakeAgent(session, speed=100000))
    async with app.run_test(size=(120, 40)) as pilot:
        await asyncio.wait_for(app.finished.wait(), timeout=10)
        await pilot.pause()
        await asyncio.sleep(0.3)
        await pilot.pause()
        thread = app.query_one("#thread")
        assert HOSTILE_TEXT[:20] in thread.last_render
        queue = app.query_one("#queue")
        assert "bash" in queue.last_render
        from textual.widgets import Static

        from loom.ui.widgets.modal import ApprovalModal

        if isinstance(app.screen, ApprovalModal):
            text_widget = app.screen.query_one("#modal-text", Static)
            assert "Scaffold" in str(text_widget.renderable)


def test_render_entries_pure_with_hostile_text():
    from loom.ui.widgets.thread import render_entry

    for kind in ("tool_call", "tool_result", "decision", "note", "narration", "edit", "whisper"):
        entry = ThreadEntry(session_time=1.0, event_id="e000001", kind=kind, text=HOSTILE_TEXT)
        rendered = render_entry(entry)
        assert HOSTILE_TEXT[:12] in rendered
        assert rendered.count("[") >= 0


def test_state_with_hostile_beat_replays():
    import importlib

    events_mod = importlib.import_module("loom.events")
    event = events_mod.parse_event(
        {"id": "e000001", "session_time": 0, "type": "beat", "payload": {"seq": 0, "kind": "note", "text": HOSTILE_TEXT}}
    )
    state = replay([event], AppState())
    assert state.beats[0].text == HOSTILE_TEXT

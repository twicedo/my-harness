"""Web cockpit server: WS round-trip with a real driver behind it."""

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from loom.driver.fake import FakeAgent
from loom.events import parse_event
from loom.web import server


class ScriptedDriver:
    def __init__(self, task: str, mode: str):
        self.task = task
        self.mode = mode
        self.approvals_received: list[tuple[str, str]] = []
        self.whispers: list[str] = []
        self.modes: list[str] = []
        self._fut: asyncio.Future | None = None
        self._n = 0

    def _ev(self, t: str, payload: dict):
        self._n += 1
        return parse_event({"id": f"e{self._n:06d}", "session_time": float(self._n), "type": t, "payload": payload})

    def events(self):
        return self._run()

    async def _run(self):
        yield self._ev("mode_change", {"mode": self.mode})
        yield self._ev("tool_call", {"call_id": "c000001", "tool": "bash", "summary": "npm test"})
        self._fut = asyncio.get_running_loop().create_future()
        yield self._ev("approval_request", {"request_id": "a000001", "tier": 2, "tool": "bash", "summary": "npm test"})
        action = await self._fut
        yield self._ev(
            "tool_result",
            {"call_id": "c000001", "ok": action == "allow", "duration_ms": 5, "output_excerpt": f"ran: {action}"},
        )

    async def submit_approval(self, request_id: str, action: str) -> None:
        self.approvals_received.append((request_id, action))
        if self._fut and not self._fut.done():
            self._fut.set_result(action)

    async def whisper(self, text: str) -> None:
        self.whispers.append(text)

    async def set_mode(self, mode) -> None:
        self.modes.append(mode)


def test_health():
    client = TestClient(server.app)
    assert client.get("/api/health").json()["ok"] is True


def test_ws_roundtrip_events_and_approval():
    driver = ScriptedDriver("run tests", "steer")
    server.set_driver_factory(_make_factory(driver))
    try:
        client = TestClient(server.app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "start", "task": "run tests", "mode": "steer"})
            seen = []
            while True:
                msg = ws.receive_json()
                if msg.get("type") == "driver_done":
                    break
                seen.append(msg)
                if msg.get("type") == "approval_request":
                    ws.send_json({"type": "approval", "request_id": msg["payload"]["request_id"], "action": "allow"})
        types = [m["type"] for m in seen]
        assert "mode_change" in types and "tool_call" in types
        assert "approval_request" in types and "tool_result" in types
        result = next(m for m in seen if m["type"] == "tool_result")
        assert result["payload"]["ok"] is True
        assert "allow" in result["payload"]["output_excerpt"]
        assert driver.approvals_received == [("a000001", "allow")]
    finally:
        server.set_driver_factory(None)


def test_ws_whisper_and_mode_relay():
    driver = ScriptedDriver("t", "steer")

    async def slow_run():
        yield driver._ev("mode_change", {"mode": "steer"})
        await asyncio.sleep(5)

    driver.events = slow_run  # type: ignore[method-assign]
    server.set_driver_factory(_make_factory(driver))
    try:
        client = TestClient(server.app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "start", "task": "t", "mode": "steer"})
            ws.receive_json()
            ws.send_json({"type": "whisper", "text": "also check logout"})
            ws.send_json({"type": "mode", "mode": "pair"})
    finally:
        server.set_driver_factory(None)
    assert driver.whispers == ["also check logout"]
    assert driver.modes == ["pair"]


def test_fake_agent_streams_over_ws():
    demo = Path(__file__).parents[1] / "loom" / "sessions" / "demo_session.jsonl"
    server.set_driver_factory(_make_factory(FakeAgent(str(demo), speed=100000)))
    try:
        client = TestClient(server.app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "start", "task": "demo", "mode": "watch"})
            types = []
            while True:
                msg = ws.receive_json()
                if msg.get("type") in ("driver_done", "driver_error"):
                    break
                types.append(msg.get("type"))
        assert "tool_call" in types
        assert "plan_update" in types
    finally:
        server.set_driver_factory(None)


def _make_factory(driver):
    async def factory(task: str, mode):
        return driver

    return factory


def test_cli_web_factory_is_awaitable(tmp_path):
    """Regression: run_web's factory must be async — the server awaits it."""
    import argparse
    import asyncio

    from loom.cli import make_web_factory

    args = argparse.Namespace(driver="fake", session=None, speed=100000)
    driver = asyncio.run(make_web_factory(args)("t", "steer"))
    assert isinstance(driver, FakeAgent)


def test_ws_cancel_relay():
    class CancelScript(ScriptedDriver):
        def __init__(self):
            super().__init__("t", "watch")
            self.cancelled: list[str] = []

        async def cancel_tool(self, call_id: str) -> None:
            self.cancelled.append(call_id)

    driver = CancelScript()
    server.set_driver_factory(_make_factory(driver))
    try:
        client = TestClient(server.app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "start", "task": "t", "mode": "watch"})
            ws.receive_json()
            ws.send_json({"type": "cancel", "call_id": "c000042"})
    finally:
        server.set_driver_factory(None)
    assert driver.cancelled == ["c000042"]

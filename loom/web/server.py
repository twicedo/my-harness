"""LOOM web cockpit: one WebSocket per session, pumping driver events.

The browser owns the reducer (mirrors loom/state.py) and all rendering;
this server only bridges the AgentDriver to the socket and relays client
commands (approvals, whispers, mode) back into the driver.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from ..driver.base import AgentDriver
from ..events import Mode

DriverFactory = Callable[[str, Mode], Awaitable[AgentDriver]]

app = FastAPI(title="LOOM")
_driver_factory: DriverFactory | None = None


def set_driver_factory(factory: DriverFactory | None) -> None:
    global _driver_factory
    _driver_factory = factory


async def _default_factory(task: str, mode: Mode) -> AgentDriver:
    from ..driver.fake import FakeAgent

    demo = Path(__file__).parent.parent / "sessions" / "demo_session.jsonl"
    return FakeAgent(str(demo), speed=1.0)  # type: ignore[return-value]


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "driver": _driver_factory is not None}


@app.websocket("/ws")
async def cockpit(ws: WebSocket) -> None:
    await ws.accept()
    factory = _driver_factory or _default_factory
    try:
        start = await ws.receive_json()
    except WebSocketDisconnect:
        return
    task = str(start.get("task") or "").strip()
    mode: Mode = start.get("mode") if start.get("mode") in ("watch", "steer", "pair") else "steer"
    driver = await factory(task, mode)

    pump = asyncio.create_task(_pump(ws, driver))
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            if kind == "approval":
                await driver.submit_approval(str(msg["request_id"]), str(msg["action"]))
            elif kind == "cancel":
                cancel = getattr(driver, "cancel_tool", None)
                if cancel is not None:
                    await cancel(str(msg["call_id"]))
            elif kind == "whisper":
                await driver.whisper(str(msg["text"]))
            elif kind == "mode":
                await driver.set_mode(msg["mode"])
    except WebSocketDisconnect:
        pass
    finally:
        pump.cancel()


async def _pump(ws: WebSocket, driver: AgentDriver) -> None:
    try:
        async for event in driver.events():
            if event is None:
                break
            await ws.send_text(event.model_dump_json())
        await ws.send_json({"type": "driver_done"})
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 — report driver failure to the browser
        try:
            await ws.send_json({"type": "driver_error", "error": f"{type(e).__name__}: {e}"})
        except Exception:  # noqa: BLE001,S110 — socket already gone
            pass


_static_dir = Path(__file__).parent / "static"
if _static_dir.is_dir():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="web")
else:

    @app.get("/")
    async def index() -> dict:
        return {
            "hint": "frontend not built yet",
            "build": "npm --prefix web install && npm --prefix web run build",
        }

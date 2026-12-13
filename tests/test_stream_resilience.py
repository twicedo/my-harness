"""Stream resilience: slow trickle must stay visible, stalls must retry."""

import asyncio
import json

import httpx

import loom.driver.llm as llm_mod
from loom.driver.llm import LLMDriver


def sse_line(chunk: dict) -> bytes:
    return f"data: {json.dumps(chunk)}\n\n".encode()


async def test_slow_trickle_still_produces_beats(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_mod, "STREAM_FLUSH_S", 0.05)
    monkeypatch.setattr(llm_mod, "STREAM_BEAT_CHARS", 1000)

    async def handler(request: httpx.Request) -> httpx.Response:
        async def trickle():
            for _ in range(10):
                yield sse_line({"choices": [{"delta": {"reasoning_content": "x" * 30}}]})
                await asyncio.sleep(0.04)
            yield b"data: [DONE]\n\n"

        return httpx.Response(200, content=trickle(), headers={"content-type": "text/event-stream"}, request=request)

    driver = LLMDriver("t", root=tmp_path, transport=httpx.MockTransport(handler), api_key="k")
    events = [e async for e in driver.events()]
    narration = [e for e in events if e.type == "beat" and e.payload.kind == "narration"]
    assert len(narration) >= 2, "time-based flush should emit beats before the stream ends"


async def test_stalled_stream_retries_and_recovers(tmp_path):
    calls = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:

            async def stall():
                yield sse_line({"choices": [{"delta": {"reasoning_content": "starting…"}}]})
                await asyncio.sleep(0.2)
                raise httpx.ReadTimeout("simulated stall", request=request)

            return httpx.Response(200, content=stall(), headers={"content-type": "text/event-stream"}, request=request)
        return httpx.Response(
            200,
            content=sse_line({"choices": [{"delta": {"content": "recovered"}}]}) + b"data: [DONE]\n\n",
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    driver = LLMDriver("t", root=tmp_path, transport=httpx.MockTransport(handler), api_key="k")
    events = [e async for e in driver.events()]
    notes = [e.payload.text for e in events if e.type == "beat" and e.payload.kind == "note"]
    assert any("retrying" in t for t in notes), f"expected a retry note, got {notes}"
    beats = [e.payload.text for e in events if e.type == "beat"]
    assert any("recovered" in t for t in beats)


async def test_persistent_network_failure_ends_session_with_note(tmp_path):
    calls = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ConnectError("refused", request=request)

    driver = LLMDriver("t", root=tmp_path, transport=httpx.MockTransport(handler), api_key="k")
    events = [e async for e in driver.events()]
    notes = [e.payload.text for e in events if e.type == "beat" and e.payload.kind == "note"]
    assert calls["n"] == llm_mod.STREAM_RETRIES
    assert any("after" in t and "attempts" in t for t in notes)

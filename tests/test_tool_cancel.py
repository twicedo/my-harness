"""Stop-button flow: cancel a running bash tool; the loop resumes on its own."""

import asyncio
import json

import httpx

from loom.driver.llm import LLMDriver


def sse(chunks: list[dict]) -> bytes:
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    return (body + "data: [DONE]\n\n").encode()


def tool_call_chunks(name: str, args: dict) -> list[dict]:
    return [
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "call_1", "function": {"name": name, "arguments": ""}}
        ]}}]},
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": json.dumps(args)}}
        ]}}]},
    ]


async def test_cancel_kills_running_bash_and_flow_resumes(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        chunks = (
            tool_call_chunks("bash", {"command": "sleep 30"})
            if calls["n"] == 1
            else [{"choices": [{"delta": {"content": "adapted after stop"}}]}]
        )
        return httpx.Response(
            200, content=sse(chunks), headers={"content-type": "text/event-stream"}, request=request
        )

    driver = LLMDriver("t", root="/tmp", mode="watch", transport=httpx.MockTransport(handler), api_key="k")

    gen = driver.events()
    events = []
    cancel_task = None
    ev = await gen.__anext__()
    while True:
        try:
            ev = await asyncio.wait_for(gen.__anext__(), timeout=15)
        except StopAsyncIteration:
            break
        events.append(ev)
        if ev.type == "tool_call" and cancel_task is None:
            call_id = ev.payload.call_id

            async def cancel_later(cid=call_id):
                await asyncio.sleep(0.4)
                await driver.cancel_tool(cid)

            cancel_task = asyncio.ensure_future(cancel_later())
    if cancel_task:
        await cancel_task

    assert driver._running == {}, "registry must be empty after execution"
    result = next(e for e in events if e.type == "tool_result")
    assert not result.payload.ok
    assert result.payload.output_excerpt == "stopped by user"
    assert any(e.type == "beat" and "adapted after stop" in e.payload.text for e in events), (
        "the agent loop must continue automatically after a stop"
    )


async def test_cancel_unknown_call_is_harmless():
    driver = LLMDriver("t", root="/tmp", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})), api_key="k")
    await driver.cancel_tool("c999999")
    assert driver._running == {}

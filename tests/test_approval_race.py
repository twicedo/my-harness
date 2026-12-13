"""Regression: approval must resolve AFTER the generator has resumed.

The pump consumes approval_request and immediately requests the next event,
so by the time a human presses y the driver has already left the future in
_wait_approval's local scope. submit_approval must still find it.
"""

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


async def test_approval_resolves_after_generator_resumes(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        chunks = tool_call_chunks("bash", {"command": "echo approved-run"}) if calls["n"] == 1 else [
            {"choices": [{"delta": {"content": "done"}}]}
        ]
        return httpx.Response(
            200, content=sse(chunks), headers={"content-type": "text/event-stream"}, request=request
        )

    driver = LLMDriver("run echo", root=tmp_path, mode="steer", transport=httpx.MockTransport(handler), api_key="test-key")

    gen = driver.events()
    approval = None
    ev = await gen.__anext__()
    while ev.type != "approval_request":
        ev = await gen.__anext__()
        if ev.type == "approval_request":
            approval = ev
    assert approval is not None

    next_event = asyncio.ensure_future(gen.__anext__())
    await asyncio.sleep(0.05)
    assert not next_event.done(), "generator should be suspended waiting for the approval"

    await driver.submit_approval(approval.payload.request_id, "allow")
    result = await asyncio.wait_for(next_event, timeout=5)
    assert result.type == "tool_result"
    assert result.payload.ok
    assert "approved-run" in result.payload.output_excerpt


async def test_submit_approval_for_unknown_request_is_harmless(tmp_path):
    driver = LLMDriver("t", root=tmp_path, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})), api_key="k")
    await driver.submit_approval("a999999", "allow")

import asyncio
import json

import httpx
import pytest

from loom.driver.llm import LLMDriver


def chat_response(request: httpx.Request, content=None, tool_calls=None) -> httpx.Response:
    body = json.loads(request.content)
    if body.get("stream"):
        return sse_response(content=content, tool_calls=tool_calls, request=request)
    message: dict = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return httpx.Response(
        200,
        json={
            "choices": [{"message": message}],
            "usage": {"prompt_tokens": 500, "completion_tokens": 10},
        },
        request=request,
    )


def sse_response(content=None, tool_calls=None, request=None) -> httpx.Response:
    lines: list = []
    if content:
        for i in range(0, len(content), 40):
            lines.append({"choices": [{"delta": {"content": content[i : i + 40]}}]})
    if tool_calls:
        for idx, tc in enumerate(tool_calls):
            lines.append(
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": idx,
                                        "id": tc["id"],
                                        "type": "function",
                                        "function": {"name": tc["function"]["name"], "arguments": ""},
                                    }
                                ]
                            }
                        }
                    ]
                }
            )
            lines.append(
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {"index": idx, "function": {"arguments": tc["function"]["arguments"]}}
                                ]
                            }
                        }
                    ]
                }
            )
    lines.append({"choices": [{}]})
    text = "".join(f"data: {json.dumps(l)}\n\n" for l in lines) + "data: [DONE]\n\n"
    return httpx.Response(
        200,
        content=text.encode(),
        headers={"content-type": "text/event-stream"},
        request=request or httpx.Request("POST", "https://mock/v1/chat/completions"),
    )


def tool_call(name: str, args: dict, id="call_1"):
    return {
        "id": id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


async def collect(driver: LLMDriver, max_events: int = 500) -> list:
    events = []
    async for event in driver.events():
        events.append(event)
        if len(events) >= max_events:
            break
    return events


async def test_tool_loop_reads_file_and_finishes(tmp_path):
    (tmp_path / "note.txt").write_text("hello world")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return chat_response(request, tool_calls=[tool_call("read_file", {"path": "note.txt"})])
        body = json.loads(request.content)
        assert body["messages"][-1]["role"] == "tool"
        assert "hello world" in body["messages"][-1]["content"]
        return chat_response(request, content="done: file read")

    driver = LLMDriver("read the note", root=tmp_path, transport=httpx.MockTransport(handler), api_key="test-key")
    events = await collect(driver)

    types = [e.type for e in events]
    assert "tool_call" in types and "tool_result" in types
    assert "checkpoint" in types and "context_usage" in types
    result = next(e for e in events if e.type == "tool_result")
    assert result.payload.ok is True and "hello world" in result.payload.output_excerpt
    beat = next(e for e in reversed(events) if e.type == "beat")
    assert "done" in beat.payload.text


async def test_steer_mode_blocks_write_until_approval(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return chat_response(request, tool_calls=[tool_call("write_file", {"path": "new.txt", "content": "a\nb"})])
        return chat_response(request, content="written")

    driver = LLMDriver("write file", root=tmp_path, mode="steer", transport=httpx.MockTransport(handler), api_key="test-key")

    async def collect_with_approval() -> list:
        events = []
        async for event in driver.events():
            events.append(event)
            if event.type == "approval_request":
                await driver.submit_approval(event.payload.request_id, "allow")
        return events

    events = await collect_with_approval()
    types = [e.type for e in events]
    assert "approval_request" in types and "edit_proposal" in types
    result = next(e for e in events if e.type == "tool_result")
    assert result.payload.ok
    assert (tmp_path / "new.txt").read_text() == "a\nb"


async def test_deny_blocks_execution(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return chat_response(request, tool_calls=[tool_call("bash", {"command": "echo should-not-run"})])
        body = json.loads(request.content)
        assert "denied" in body["messages"][-1]["content"]
        return chat_response(request, content="ok, adapting")

    driver = LLMDriver("run cmd", root=tmp_path, mode="steer", transport=httpx.MockTransport(handler), api_key="test-key")

    async def collect_with_deny() -> list:
        events = []
        async for event in driver.events():
            events.append(event)
            if event.type == "approval_request":
                await driver.submit_approval(event.payload.request_id, "deny")
        return events

    events = await collect_with_deny()
    result = next(e for e in events if e.type == "tool_result")
    assert not result.payload.ok
    assert "denied by user" in result.payload.output_excerpt


async def test_watch_mode_auto_allows(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return chat_response(request, tool_calls=[tool_call("bash", {"command": "echo hi"})])

    driver = LLMDriver("run", root=tmp_path, mode="watch", transport=httpx.MockTransport(handler), api_key="test-key")
    events = await collect(driver, max_events=3)
    assert not any(e.type == "approval_request" for e in events)


async def test_always_allow_records_and_skips_next(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 2:
            return chat_response(request, tool_calls=[tool_call("bash", {"command": f"echo t{calls['n']}"})])
        return chat_response(request, content="done")

    driver = LLMDriver("run twice", root=tmp_path, mode="steer", transport=httpx.MockTransport(handler), api_key="test-key")

    approvals = 0
    async for event in driver.events():
        if event.type == "approval_request":
            approvals += 1
            await driver.submit_approval(event.payload.request_id, "always_allow")
    assert approvals == 1


async def test_t3_always_blocks_even_in_watch(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return chat_response(request, tool_calls=[tool_call("bash", {"command": "rm -rf /tmp/x"})])

    driver = LLMDriver("clean", root=tmp_path, mode="watch", transport=httpx.MockTransport(handler), api_key="test-key")
    got_request = asyncio.Event()

    async def collect_and_deny() -> list:
        events = []
        async for event in driver.events():
            events.append(event)
            if event.type == "approval_request":
                got_request.set()
                await driver.submit_approval(event.payload.request_id, "allow")
        return events

    task = asyncio.create_task(collect_and_deny())
    await asyncio.wait_for(got_request.wait(), timeout=5)
    events = await asyncio.wait_for(task, timeout=10)
    request = next(e for e in events if e.type == "approval_request")
    assert request.payload.tier == 3


async def test_whisper_delivered_at_boundary(tmp_path):
    seen_messages = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen_messages.append([m.get("content", "") for m in body["messages"]])
        if len(seen_messages) == 1:
            return chat_response(request, tool_calls=[tool_call("read_file", {"path": "a.txt"})])
        return chat_response(request, content="done")

    (tmp_path / "a.txt").write_text("x")
    driver = LLMDriver("task", root=tmp_path, mode="watch", transport=httpx.MockTransport(handler), api_key="test-key")
    await driver.whisper("check the other file")
    events = await collect(driver)

    whispers = [e for e in events if e.type == "whisper"]
    assert len(whispers) == 1 and whispers[0].payload.delivered
    assert any("check the other file" in m for msgs in seen_messages[1:] for m in msgs)


async def test_plan_tool_updates_lattice(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return chat_response(
                request,
                tool_calls=[tool_call("plan", {"steps": [{"title": "a", "status": "active"}, {"title": "b", "status": "pending"}]})],
            )
        return chat_response(request, content="done")

    driver = LLMDriver("plan it", root=tmp_path, mode="watch", transport=httpx.MockTransport(handler), api_key="test-key")
    events = await collect(driver)
    plan = next(e for e in events if e.type == "plan_update")
    assert [s.title for s in plan.payload.steps] == ["a", "b"]
    assert plan.payload.steps[0].status == "active"


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("LOOM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="API key"):
        LLMDriver("task", root=".", api_key=None)


async def test_streaming_emits_progressive_beats(tmp_path):
    long_text = "working on it. " * 80

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return chat_response(request, content=long_text)

    driver = LLMDriver("do it", root=tmp_path, transport=httpx.MockTransport(handler), api_key="test-key")
    events = await collect(driver)
    narration = [e for e in events if e.type == "beat" and e.payload.kind == "narration"]
    assert len(narration) >= 2


async def test_400_falls_back_to_non_streaming(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls["n"] += 1
        if body.get("stream"):
            return httpx.Response(400, text="stream is not supported here", request=request)
        assert calls["n"] == 2
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "done without streaming"}}]},
            request=request,
        )

    driver = LLMDriver("task", root=tmp_path, transport=httpx.MockTransport(handler), api_key="test-key")
    events = await collect(driver)
    beats = [e for e in events if e.type == "beat"]
    assert any("done without streaming" in b.payload.text for b in beats)
    assert calls["n"] == 2


async def test_driver_announces_its_initial_mode(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return chat_response(request, content="done")

    for mode in ("watch", "steer", "pair"):
        driver = LLMDriver("t", root=tmp_path, mode=mode, transport=httpx.MockTransport(handler), api_key="test-key")
        events = await collect(driver)
        assert events[0].type == "mode_change"
        assert events[0].payload.mode == mode


def sse_reasoning_response(content=None, reasoning=None, request=None) -> httpx.Response:
    lines: list = []
    if reasoning:
        for i in range(0, len(reasoning), 60):
            lines.append({"choices": [{"delta": {"reasoning_content": reasoning[i : i + 60]}}]})
    if content:
        lines.append({"choices": [{"delta": {"content": content}}]})
    lines.append({"choices": [{}]})
    text = "".join(f"data: {json.dumps(l)}\n\n" for l in lines) + "data: [DONE]\n\n"
    return httpx.Response(
        200,
        content=text.encode(),
        headers={"content-type": "text/event-stream"},
        request=request or httpx.Request("POST", "https://mock/v1/chat/completions"),
    )


async def test_reasoning_deltas_surface_as_beats(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return sse_reasoning_response(
            content="done",
            reasoning="analyzing the task in depth. " * 30,
            request=request,
        )

    driver = LLMDriver("think", root=tmp_path, transport=httpx.MockTransport(handler), api_key="test-key")
    events = await collect(driver)
    narration = [e for e in events if e.type == "beat" and e.payload.kind == "narration"]
    assert narration, "reasoning must be visible, not silent"
    assert any("analyzing" in b.payload.text for b in narration)

import httpx


def handler_410(request: httpx.Request) -> httpx.Response:
    return httpx.Response(410, text="model retired", request=request)


def test_410_is_reported_as_beat_not_crash(tmp_path):
    from loom.driver.llm import LLMDriver

    driver = LLMDriver(
        "task",
        root=tmp_path,
        model="nvidia/retired-model",
        transport=httpx.MockTransport(handler_410),
        api_key="test-key",
    )

    async def collect() -> list:
        return [event async for event in driver.events()]

    events = asyncio_run(collect())
    assert events, "stream should not be empty"
    last_beat = [e for e in events if e.type == "beat"][-1]
    assert "410" in last_beat.payload.text
    assert "--list-models" in last_beat.payload.text


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)


def test_list_models_prints_ids(monkeypatch, capsys):
    monkeypatch.setenv("LOOM_API_KEY", "test-key")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [{"id": "z-model"}, {"id": "a-model"}]},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    from loom import cli

    async def fake_list_models(args):
        import httpx as _httpx

        resp = await _httpx.AsyncClient(transport=transport).get(
            "https://mock/v1/models", headers={"Authorization": "Bearer test-key"}
        )
        resp.raise_for_status()
        ids = sorted(m["id"] for m in resp.json().get("data", []))
        print("models available:")
        for i in ids:
            print(f"  {i}")
        return 0

    monkeypatch.setattr(cli, "list_models", fake_list_models)
    rc = cli.main(["--driver", "llm", "--list-models"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "a-model" in out and "z-model" in out


def test_403_hint_names_env_var(tmp_path):
    from loom.driver.llm import LLMDriver

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"status": 403, "title": "Forbidden"}, request=request)

    driver = LLMDriver("task", root=tmp_path, transport=httpx.MockTransport(handler), api_key="test-key")
    events = asyncio_run(collect(driver))
    beat = [e for e in events if e.type == "beat"][-1]
    assert "403" in beat.payload.text and "LOOM_API_KEY" in beat.payload.text


def collect(driver):
    async def _collect() -> list:
        return [event async for event in driver.events()]

    return _collect()


def test_check_survives_empty_choices_chunk(capsys):
    """NIM sends a final usage chunk with choices: [] — parsing must not crash."""
    chunk = {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 1}}
    delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
    assert delta == {}


def test_driver_handles_empty_choices_chunk(tmp_path):
    from loom.driver.llm import LLMDriver

    def handler(request: httpx.Request) -> httpx.Response:
        body = (
            'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":9,"completion_tokens":1}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(
            200,
            content=body.encode(),
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    driver = LLMDriver("t", root=tmp_path, transport=httpx.MockTransport(handler), api_key="test-key")

    async def collect() -> list:
        return [event async for event in driver.events()]

    events = asyncio_run(collect())
    assert any(e.type == "beat" and "hi" in e.payload.text for e in events)

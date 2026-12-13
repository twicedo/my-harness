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

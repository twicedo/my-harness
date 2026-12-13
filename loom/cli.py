"""Entry point: loom --demo | --session <file.jsonl> | --driver llm --task ..."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .driver.fake import FakeAgent
from .events import parse_jsonl
from .state import AppState, replay

DEMO_SESSION = Path(__file__).parent / "sessions" / "demo_session.jsonl"


def _load(path: str | None) -> list:
    return parse_jsonl(Path(path or DEMO_SESSION).read_text(encoding="utf-8"))


def run_headless(path: str | None) -> AppState:
    events = _load(path)
    return replay(events)


async def run_live(path: str | None, speed: float) -> int:
    driver = FakeAgent(path or DEMO_SESSION, speed=speed)
    state = AppState()
    count = 0
    async for event in driver.events():
        if event is None:
            break
        state = replay([event], state)
        count += 1
    print(f"played {count} events in {state.session_time:.1f}s of session time")
    return 0


def summarize(state: AppState) -> str:
    lines = [
        f"session_time : {state.session_time:.1f}s",
        f"last_event   : {state.last_event_id}",
        f"focus        : {state.focus_path or '—'}"
        + (" (modified)" if state.focus_modified else ""),
        "plan         : "
        + "; ".join(f"{s.status[0].upper()} {s.title}" for s in state.plan),
        f"queue        : {len(state.queue)} pending"
        + (f", modal: {state.pending_modal.tool}" if state.pending_modal else ""),
        f"ghost        : {state.ghost.path if state.ghost else '—'}",
        f"tokens       : {state.tokens_total:,}"
        + (f" / ctx {state.context.tokens:,}/{state.context.budget:,}" if state.context else ""),
        f"diff         : +{state.added} −{state.removed} across {len(state.ledger)} ledger entries",
        f"checkpoints  : {len(state.checkpoints)}",
        f"whispers     : {len(state.whispers)}",
        f"mode         : {state.mode}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="loom", description="LOOM agent cockpit")
    parser.add_argument("--demo", action="store_true", help="play the bundled demo session (FakeAgent)")
    parser.add_argument("--session", metavar="FILE", help="play a scripted JSONL session (FakeAgent)")
    parser.add_argument("--speed", type=float, default=1.0, help="FakeAgent time compression factor")
    parser.add_argument("--headless", action="store_true", help="replay instantly, no timing")
    parser.add_argument(
        "--driver", choices=["fake", "llm"], default="fake", help="agent driver (default fake)"
    )
    parser.add_argument("task", nargs="?", help="task for the llm driver")
    parser.add_argument("--model", default=None, help="model name (default $LOOM_MODEL)")
    parser.add_argument("--base-url", default=None, help="OpenAI-compatible base URL (default $LOOM_BASE_URL)")
    parser.add_argument("--api-key-env", default=None, help="env var holding the API key (default LOOM_API_KEY)")
    parser.add_argument("--root", default=".", help="project root the agent works in")
    parser.add_argument("--mode", choices=["watch", "steer", "pair"], default="steer")
    parser.add_argument("--budget", type=int, default=131072, help="context budget for the gauge")
    parser.add_argument(
        "--list-models", action="store_true", help="list model ids available to your key, then exit"
    )
    parser.add_argument(
        "--check", action="store_true", help="one-shot API smoke test: key, endpoint, model, streaming"
    )
    parser.add_argument("--web", action="store_true", help="serve the React web cockpit instead of the TUI")
    parser.add_argument("--host", default="127.0.0.1", help="web cockpit bind host")
    parser.add_argument("--port", type=int, default=8000, help="web cockpit port")
    args = parser.parse_args(argv)

    if args.list_models:
        return asyncio.run(list_models(args))
    if args.check:
        return asyncio.run(check_api(args))
    if args.web:
        return run_web(args)

    path = args.session if args.session else (DEMO_SESSION if args.demo else None)

    if args.driver == "llm":
        return run_llm_ui(args)
    if args.headless:
        print(summarize(run_headless(path)))
        return 0
    return asyncio.run(run_live(path, args.speed))


async def check_api(args) -> int:
    import httpx

    from .driver.llm import DEFAULT_BASE_URL, DEFAULT_MODEL, _resolve_api_key

    base_url = (args.base_url or _env_or("LOOM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    model = args.model or _env_or("LOOM_MODEL") or DEFAULT_MODEL
    try:
        key = _resolve_api_key(args.api_key_env)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    print(f"endpoint : {base_url}")
    print(f"model    : {model}")
    print(f"key      : set ({key[:8]}…)")
    client = httpx.AsyncClient(timeout=60, headers={"Authorization": f"Bearer {key}"})
    try:
        resp = await client.get(f"{base_url}/models")
        print(f"models   : HTTP {resp.status_code}" + (" ✓" if resp.status_code == 200 else " ✗"))
        resp.raise_for_status()
    except httpx.HTTPError as e:
        print(f"error    : {e}", file=sys.stderr)
        return 1

    for label, body in (
        ("plain    ", {"model": model, "messages": [{"role": "user", "content": "Reply with exactly: OK"}]}),
        ("streaming", {"model": model, "messages": [{"role": "user", "content": "Reply with exactly: OK"}], "stream": True}),
        ("tools    ", {"model": model, "messages": [{"role": "user", "content": "hi"}], "tools": [{"type": "function", "function": {"name": "noop", "description": "do nothing", "parameters": {"type": "object", "properties": {}}}}]}),
    ):
        try:
            if "stream" in body:
                text = ""
                async with client.stream("POST", f"{base_url}/chat/completions", json=body) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if line.startswith("data:") and "[DONE]" not in line:
                            try:
                                chunk = json.loads(line[5:])
                                delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                                text += delta.get("content") or ""
                            except json.JSONDecodeError:
                                pass
                print(f"{label}: HTTP 200 ✓ reply={text.strip()[:40]!r}")
            else:
                resp = await client.post(f"{base_url}/chat/completions", json=body)
                resp.raise_for_status()
                reply = resp.json()["choices"][0]["message"].get("content")
                print(f"{label}: HTTP 200 ✓ reply={(reply or '')[:40]!r}")
        except httpx.HTTPError as e:
            detail = ""
            if isinstance(e, httpx.HTTPStatusError):
                detail = f" · {e.response.text[:200]}"
            print(f"{label}: HTTP error ✗ {e}{detail}", file=sys.stderr)
            return 1
    print("\nall checks passed — the cockpit should work; run:")
    print("  uv run loom --driver llm '<task>' --mode steer")
    return 0


async def list_models(args) -> int:
    import httpx

    from .driver.llm import _resolve_api_key

    base_url = (args.base_url or _env_or("LOOM_BASE_URL") or "https://integrate.api.nvidia.com/v1").rstrip("/")
    try:
        key = _resolve_api_key(args.api_key_env)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    try:
        resp = await httpx.AsyncClient(timeout=30).get(
            f"{base_url}/models", headers={"Authorization": f"Bearer {key}"}
        )
        resp.raise_for_status()
    except httpx.HTTPError as e:
        print(f"error: cannot reach {base_url}: {e}", file=sys.stderr)
        return 1
    ids = sorted(m["id"] for m in resp.json().get("data", []))
    print(f"models available at {base_url}:")
    for i in ids:
        print(f"  {i}")
    print("\npick one: loom --driver llm --model <id> '<task>'")
    return 0


def _env_or(name: str) -> str | None:
    import os

    return os.environ.get(name)


def make_web_factory(args):
    from .driver.fake import FakeAgent
    from .driver.llm import LLMDriver

    async def factory(task: str, mode):
        if args.driver == "llm":
            return LLMDriver(
                task,
                model=args.model,
                base_url=args.base_url,
                api_key=args.api_key_env,
                root=args.root,
                budget=args.budget,
                mode=mode,
            )
        return FakeAgent(args.session if args.session else DEMO_SESSION, speed=args.speed)

    return factory


def run_web(args) -> int:
    import uvicorn

    from .web import server

    server.set_driver_factory(make_web_factory(args))
    print(f"loom web cockpit → http://{args.host}:{args.port}")
    uvicorn.run(server.app, host=args.host, port=args.port, log_level="warning")
    return 0


def run_llm_ui(args) -> int:
    from .driver.llm import LLMDriver
    from .ui.app import LoomApp

    if not args.task:
        print("error: the llm driver needs a task: loom --driver llm 'fix the failing test'", file=sys.stderr)
        return 2
    driver = LLMDriver(
        args.task,
        model=args.model,
        base_url=args.base_url,
        api_key=args.api_key_env,
        root=args.root,
        budget=args.budget,
        mode=args.mode,
    )
    app = LoomApp(driver)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

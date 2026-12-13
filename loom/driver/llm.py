"""LLMDriver: a real agent loop over any OpenAI-compatible chat endpoint.

NVIDIA Nemotron (NIM), OpenAI, Mistral, vLLM, Ollama — all speak the same
shape. Provider is configured generically:

    LOOM_BASE_URL  (default https://integrate.api.nvidia.com/v1)
    LOOM_API_KEY   (falls back to NVIDIA_API_KEY, OPENAI_API_KEY)
    LOOM_MODEL     (default nvidia/nemotron-3.5-super-vl-120b-a12b)

The driver translates the loop into the 11 typed events; approvals block
the *tool execution* (the adapter's job) while the UI stays non-blocking.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx

from ..events import (
    ApprovalRequestEvent,
    ApprovalRequestPayload,
    BeatEvent,
    BeatPayload,
    CheckpointEvent,
    CheckpointPayload,
    ContextUsageEvent,
    ContextUsagePayload,
    EditProposalEvent,
    EditProposalPayload,
    Mode,
    ModeChangeEvent,
    ModeChangePayload,
    PlanUpdateEvent,
    PlanUpdatePayload,
    ToolCallEvent,
    ToolCallPayload,
    ToolResultEvent,
    ToolResultPayload,
    WhisperEvent,
    WhisperPayload,
)
from ..tools import (
    BASH_TIMEOUT_S,
    TOOL_SPECS,
    args_json,
    classify_tier,
    execute,
    execute_bash_cancellable,
    kill_bash,
)

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
CHAT_TIMEOUT_S = 120.0
STREAM_READ_TIMEOUT_S = 90.0
STREAM_BEAT_CHARS = 120
STREAM_FLUSH_S = 2.0
STREAM_RETRIES = 3
MAX_REASONING_CHARS = 1600
MAX_OUTPUT_CHARS = 12000


class _StreamUnsupported(Exception):
    pass

SYSTEM_PROMPT = """You are the agent inside LOOM, a terminal cockpit for coding work.
Work like a senior engineer on the user's repository: small steps, verify with
tests/builds, keep outputs terse (the UI compresses prose into one-line beats).

Rules:
- Use the provided tools. read_file/list_dir are free; writes and bash need
  approval and may wait for the user — never retry a denied action.
- Call `plan` early with the steps, and again whenever the plan changes.
- Prefer edit_file with exact snippets over rewriting whole files.
- When the task is done, reply with a short summary and no tool calls.
"""


def est_tokens(text: str | None) -> int:
    return max(1, len(text) // 4) if text else 0


def timed_execute(name: str, args: dict, root: Path):
    t0 = time.monotonic()
    outcome = execute(name, args, root)
    return outcome, int((time.monotonic() - t0) * 1000)


def _resolve_api_key(explicit: str | None) -> str:
    import os

    for name in (explicit, "LOOM_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY"):
        if name and os.environ.get(name):
            return os.environ[name]
        if name and name not in ("LOOM_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY"):
            return name
    raise RuntimeError(
        "no API key: set LOOM_API_KEY (or NVIDIA_API_KEY / OPENAI_API_KEY), "
        "or pass --api-key-env NAME"
    )


class LLMDriver:
    def __init__(
        self,
        task: str,
        *,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        root: str | Path | None = None,
        budget: int = 131072,
        max_iters: int = 40,
        mode: Mode = "steer",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.task = task
        self.model = model or _env("LOOM_MODEL") or DEFAULT_MODEL
        self.base_url = (base_url or _env("LOOM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = _resolve_api_key(api_key)
        self.root = Path(root) if root else Path.cwd()
        self.budget = budget
        self.max_iters = max_iters
        self.mode: Mode = mode
        self._transport = transport
        self._approvals: dict[str, asyncio.Future] = {}
        self._running: dict = {}
        self._stopped: set[str] = set()
        self._whispers: list[str] = []
        self._always_allow: set[str] = set()
        self._counter = 0
        self._last_event_id: str | None = None

    def events(self):
        return self._run()

    async def _run(self):
        self._start = time.monotonic()
        headers = {"Authorization": f"Bearer {self.api_key}"}
        client = httpx.AsyncClient(
            transport=self._transport,
            timeout=httpx.Timeout(CHAT_TIMEOUT_S, read=STREAM_READ_TIMEOUT_S),
            headers=headers,
        )
        sys_tokens = est_tokens(SYSTEM_PROMPT)
        tools_tokens = est_tokens(json.dumps(TOOL_SPECS))
        files_tokens = 0
        try:
            yield self._event("mode_change", ModeChangePayload(mode=self.mode))
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": self.task},
            ]
            for iteration in range(self.max_iters):
                for whisper_event in self._take_whispers():
                    yield whisper_event
                    messages.append({"role": "user", "content": f"[whisper] {whisper_event.payload.text}"})
                usage = self._estimate_usage(messages, sys_tokens, tools_tokens, files_tokens)
                yield self._event(
                    "context_usage",
                    ContextUsagePayload(
                        tokens=usage["total"],
                        budget=self.budget,
                        segments={
                            "sys": usage["sys"],
                            "tools": usage["tools"],
                            "chat": usage["chat"],
                            "files": usage["files"],
                        },
                    ),
                )
                buffer = ""
                reasoning_buffer = ""
                content = ""
                raw_calls: list = []
                last_flush = time.monotonic()
                attempt = 0
                while True:
                    try:
                        async for kind_, item in self._stream_chat(client, messages):
                            now = time.monotonic()
                            due = now - last_flush >= STREAM_FLUSH_S
                            if kind_ == "reasoning":
                                reasoning_buffer += item
                                if len(reasoning_buffer) >= STREAM_BEAT_CHARS or (reasoning_buffer and due):
                                    yield self._event(
                                        "beat",
                                        BeatPayload(
                                            seq=iteration,
                                            kind="narration",
                                            text=f"… {reasoning_buffer[:MAX_REASONING_CHARS]}",
                                            tokens=est_tokens(reasoning_buffer),
                                        ),
                                    )
                                    reasoning_buffer = ""
                                    last_flush = now
                            elif kind_ == "delta":
                                buffer += item
                                if len(buffer) >= STREAM_BEAT_CHARS or (buffer and due):
                                    yield self._event(
                                        "beat",
                                        BeatPayload(
                                            seq=iteration,
                                            kind="narration",
                                            text=buffer[:MAX_OUTPUT_CHARS],
                                            tokens=est_tokens(buffer),
                                        ),
                                    )
                                    buffer = ""
                                    last_flush = now
                            else:
                                content, raw_calls = item
                        break
                    except _StreamUnsupported:
                        content, raw_calls = await self._plain_chat(client, messages)
                        buffer = content
                        break
                    except httpx.HTTPStatusError as e:
                        yield self._api_error_beat(iteration, e)
                        return
                    except httpx.RequestError as e:
                        attempt += 1
                        if attempt >= STREAM_RETRIES:
                            yield self._event(
                                "beat",
                                BeatPayload(
                                    seq=iteration,
                                    kind="note",
                                    text=f"network error talking to {self.base_url} after {attempt} attempts: {e}",
                                ),
                            )
                            return
                        yield self._event(
                            "beat",
                            BeatPayload(
                                seq=iteration,
                                kind="note",
                                text=f"connection issue ({type(e).__name__}); retrying "
                                f"{attempt + 1}/{STREAM_RETRIES}…",
                            ),
                        )
                        await asyncio.sleep(min(2.0 * attempt, 5.0))
                        last_flush = time.monotonic()
                if reasoning_buffer.strip():
                    yield self._event(
                        "beat",
                        BeatPayload(
                            seq=iteration,
                            kind="narration",
                            text=f"… {reasoning_buffer[:MAX_REASONING_CHARS]}",
                            tokens=est_tokens(reasoning_buffer),
                        ),
                    )
                if buffer.strip():
                    yield self._event(
                        "beat",
                        BeatPayload(
                            seq=iteration,
                            kind="narration" if raw_calls else "note",
                            text=buffer[:MAX_OUTPUT_CHARS],
                            tokens=est_tokens(buffer),
                        ),
                    )
                if content.strip():
                    yield self._event(
                        "checkpoint",
                        CheckpointPayload(
                            checkpoint_id=f"k{self._counter:06d}",
                            event_id=self._last_event_id or "e000000",
                            label=f"after assistant turn {iteration + 1}",
                        ),
                    )
                if not raw_calls:
                    break
                assistant: dict = {"role": "assistant", "content": content or None}
                assistant["tool_calls"] = raw_calls
                messages.append(assistant)
                for tc in raw_calls:
                    name = tc["function"]["name"]
                    try:
                        args = json.loads(tc["function"].get("arguments") or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    call_id = f"c{self._next_call():06d}"
                    yield self._event(
                        "tool_call",
                        ToolCallPayload(
                            call_id=call_id,
                            tool=name,
                            summary=args_json(args)[:200],
                            detail=args_json(args)[:2000],
                            file=args.get("path") if isinstance(args, dict) else None,
                        ),
                    )
                    tier = classify_tier(name, args)
                    denied = False
                    duration_ms = 0
                    if name == "plan":
                        yield self._event("plan_update", PlanUpdatePayload(steps=[
                            {"id": f"s{i + 1:02d}", "title": s["title"], "status": s["status"]}
                            for i, s in enumerate(args.get("steps", []))
                        ]))
                        outcome, duration_ms = await self._execute_tool(name, args, call_id)
                    else:
                        if tier >= 2 and not self._auto_allowed(name, tier):
                            proposal = None
                            if name in ("write_file", "edit_file"):
                                proposal = self._proposal(name, args)
                                yield self._event("edit_proposal", proposal)
                            request_id = f"a{self._next_call():06d}"
                            self._approvals[request_id] = asyncio.get_running_loop().create_future()
                            yield self._event(
                                "approval_request",
                                ApprovalRequestPayload(
                                    request_id=request_id,
                                    tier=tier,
                                    tool=name,
                                    summary=args_json(args)[:200],
                                    proposal_id=proposal.proposal_id if proposal else None,
                                ),
                            )
                            action = await self._wait_approval(request_id, name)
                            if action in ("deny",):
                                denied = True
                                outcome = None
                            else:
                                outcome, duration_ms = await self._execute_tool(name, args, call_id)
                        else:
                            outcome, duration_ms = await self._execute_tool(name, args, call_id)
                    if denied:
                        result_text = "denied by user; do not retry, adapt"
                        ok = False
                    else:
                        assert outcome is not None
                        result_text = outcome.output
                        ok = outcome.ok
                        if outcome.file and name == "read_file":
                            files_tokens += est_tokens(outcome.output)
                    yield self._event(
                        "tool_result",
                        ToolResultPayload(
                            call_id=call_id,
                            ok=ok,
                            exit_code=None if denied else (0 if ok else 1),
                            duration_ms=duration_ms,
                            output_excerpt=result_text[:MAX_OUTPUT_CHARS],
                            tokens=est_tokens(result_text),
                        ),
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", call_id),
                            "content": result_text[:MAX_OUTPUT_CHARS],
                        }
                    )
        finally:
            await client.aclose()

    async def _stream_chat(self, client: httpx.AsyncClient, messages: list):
        """Yield ("delta"|"reasoning", text) as tokens arrive, then ("end", (content, tool_calls))."""
        body = {"model": self.model, "messages": messages, "tools": TOOL_SPECS, "stream": True}
        parts: list[str] = []
        reasoning_chars = 0
        slots: dict[int, dict] = {}
        async with client.stream("POST", f"{self.base_url}/chat/completions", json=body) as resp:
            if resp.status_code >= 400:
                raw = (await resp.aread()).decode(errors="replace")
                if resp.status_code == 400:
                    raise _StreamUnsupported(raw[:300])
                resp.raise_for_status()
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or [{}]
                delta = choices[0].get("delta") or {}
                reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning and reasoning_chars < MAX_REASONING_CHARS:
                    reasoning_chars += len(reasoning)
                    yield "reasoning", reasoning
                if delta.get("content"):
                    parts.append(delta["content"])
                    yield "delta", delta["content"]
                for tc in delta.get("tool_calls") or []:
                    idx = tc.get("index", 0)
                    slot = slots.setdefault(idx, {"id": None, "name": "", "args": ""})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["name"] = fn["name"]
                    if fn.get("arguments"):
                        slot["args"] += fn["arguments"]
        content = "".join(parts)
        calls = [
            {
                "id": slot["id"] or f"call_{i}",
                "type": "function",
                "function": {"name": slot["name"], "arguments": slot["args"] or "{}"},
            }
            for i, slot in sorted(slots.items())
        ]
        yield "end", (content, calls)

    async def _plain_chat(self, client: httpx.AsyncClient, messages: list) -> tuple[str, list]:
        body = {"model": self.model, "messages": messages, "tools": TOOL_SPECS}
        resp = await client.post(f"{self.base_url}/chat/completions", json=body)
        resp.raise_for_status()
        message = resp.json()["choices"][0]["message"]
        return message.get("content") or "", message.get("tool_calls") or []

    def _api_error_beat(self, iteration: int, e: httpx.HTTPStatusError):
        hint = ""
        if e.response.status_code in (404, 410):
            hint = (
                f" — model {self.model!r} is unknown or retired here."
                " List what your key can see: loom --driver llm --list-models"
                " (then pass --model <id>)"
            )
        elif e.response.status_code in (401, 403):
            hint = (
                " — the key LOOM sent was rejected. Check that LOOM_API_KEY"
                " (or --api-key-env NAME) holds THIS provider's key in THIS shell:"
                " `echo ${LOOM_API_KEY:+set}`; other shells/vars (OPENAI_API_KEY)"
                " may hold a different key."
            )
        return self._event(
            "beat",
            BeatPayload(
                seq=iteration,
                kind="note",
                text=f"API error {e.response.status_code} from {self.base_url}{hint}"
                f" · {e.response.text[:300]}",
            ),
        )

    def _auto_allowed(self, name: str, tier: int) -> bool:
        if tier >= 3:
            return False
        if name in self._always_allow:
            return True
        return self.mode == "watch"

    async def _wait_approval(self, request_id: str, tool_name: str) -> str:
        fut = self._approvals.get(request_id)
        if fut is None:
            return "deny"
        try:
            action = await fut
        finally:
            self._approvals.pop(request_id, None)
        if action == "always_allow":
            self._always_allow.add(tool_name)
            return "allow"
        return action

    def _take_whispers(self) -> list:
        events = []
        for text in self._whispers:
            self._counter += 1
            events.append(
                self._event(
                    "whisper",
                    WhisperPayload(
                        whisper_id=f"w{self._counter:06d}",
                        text=text,
                        delivered=True,
                        delivered_at=self._session_time(),
                    ),
                )
            )
        self._whispers.clear()
        return events

    async def cancel_tool(self, call_id: str) -> None:
        proc = self._running.get(call_id)
        if proc is not None:
            self._stopped.add(call_id)
            kill_bash(proc)

    async def _execute_tool(self, name: str, args: dict, call_id: str):
        if name == "bash":
            t0 = time.monotonic()
            outcome = await asyncio.to_thread(
                execute_bash_cancellable,
                args.get("command", ""),
                self.root,
                BASH_TIMEOUT_S,
                self._running,
                call_id,
            )
            if call_id in self._stopped:
                self._stopped.discard(call_id)
                outcome = type(outcome)(ok=False, output="stopped by user", tier=outcome.tier)
            return outcome, int((time.monotonic() - t0) * 1000)
        return await asyncio.to_thread(timed_execute, name, args, self.root)

    async def submit_approval(self, request_id: str, action: str) -> None:
        fut = self._approvals.get(request_id)
        if fut is not None and not fut.done():
            fut.set_result(action)

    async def whisper(self, text: str) -> None:
        self._whispers.append(text)

    async def set_mode(self, mode: Mode) -> None:
        self.mode = mode

    def _proposal(self, name: str, args: dict) -> EditProposalPayload:
        self._counter += 1
        old = args.get("old", "") if name == "edit_file" else ""
        new = args.get("new", "") if name == "edit_file" else args.get("content", "")
        added = len(new.splitlines())
        removed = len(old.splitlines())
        return EditProposalPayload(
            proposal_id=f"p{self._counter:06d}",
            path=args["path"],
            language=Path(args["path"]).suffix.lstrip(".") or "text",
            hunks=[{"old": old, "new": new}],
            added=added,
            removed=removed,
        )

    def _next_call(self) -> int:
        self._counter += 1
        return self._counter

    def _session_time(self) -> float:
        return time.monotonic() - self._start

    def _event(self, type_: str, payload):
        self._counter += 1
        event_id = f"e{self._counter:06d}"
        self._last_event_id = event_id
        cls = {
            "beat": BeatEvent,
            "tool_call": ToolCallEvent,
            "tool_result": ToolResultEvent,
            "edit_proposal": EditProposalEvent,
            "approval_request": ApprovalRequestEvent,
            "plan_update": PlanUpdateEvent,
            "context_usage": ContextUsageEvent,
            "checkpoint": CheckpointEvent,
            "whisper": WhisperEvent,
            "mode_change": ModeChangeEvent,
        }[type_]
        return cls(id=event_id, session_time=self._session_time(), payload=payload)

    def _estimate_usage(self, messages: list, sys: int, tools: int, files: int) -> dict:
        chat = sum(est_tokens(m.get("content", "")) for m in messages)
        total = sys + tools + files + chat
        return {"total": total, "sys": sys, "tools": tools, "chat": chat, "files": files}


def _env(name: str) -> str | None:
    import os

    return os.environ.get(name)

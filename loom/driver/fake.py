"""FakeAgent: plays scripted JSONL sessions with realistic timing."""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

from ..events import (
    ApprovalAction,
    Mode,
    WhisperEvent,
    WhisperPayload,
    encode_event,
    next_event_id,
    parse_jsonl,
)


class FakeAgent:
    def __init__(
        self,
        session_path: str | Path,
        speed: float = 1.0,
        seed: int = 7,
    ) -> None:
        self.speed = max(speed, 0.001)
        events = parse_jsonl(Path(session_path).read_text(encoding="utf-8"))
        self._script: list = sorted(events, key=lambda e: e.session_time)
        self._rng = random.Random(seed)
        self._pending_whispers: list[str] = []
        self._mode: Mode = "watch"
        self._running = False
        self._last_time = 0.0
        self._last_id: str | None = None

    async def events(self):
        if self._running:
            raise RuntimeError("FakeAgent.events() can only be consumed once")
        self._running = True
        prev_t = 0.0
        for event in self._script:
            delta = event.session_time - prev_t
            prev_t = event.session_time
            if delta > 0:
                await asyncio.sleep(self._scaled(delta))
            if self._pending_whispers and event.type in ("tool_result", "checkpoint", "beat"):
                for text in self._pending_whispers:
                    self._last_id = next_event_id(self._last_id)
                    whisper = WhisperEvent(
                        id=self._last_id,
                        session_time=prev_t,
                        payload=WhisperPayload(
                            whisper_id=f"w{int(self._last_id[1:]):06d}", text=text
                        ),
                    )
                    yield whisper
                self._pending_whispers.clear()
            self._last_id = event.id
            yield event
        if self._pending_whispers:
            for text in self._pending_whispers:
                self._last_id = next_event_id(self._last_id)
                whisper = WhisperEvent(
                    id=self._last_id,
                    session_time=prev_t,
                    payload=WhisperPayload(whisper_id=f"w{int(self._last_id[1:]):06d}", text=text),
                )
                yield whisper
            self._pending_whispers.clear()
        yield None

    def _scaled(self, seconds: float) -> float:
        jitter = self._rng.uniform(0.85, 1.15)
        return (seconds * jitter) / self.speed

    async def submit_approval(self, request_id: str, action: ApprovalAction) -> None:
        return None

    async def whisper(self, text: str) -> None:
        self._pending_whispers.append(text)

    async def set_mode(self, mode: Mode) -> None:
        self._mode = mode

    @property
    def mode(self) -> Mode:
        return self._mode

    def encode_script(self) -> str:
        return "".join(encode_event(e) + "\n" for e in self._script)

"""AgentDriver protocol — the seam between LOOM and any agent harness."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from ..events import ApprovalAction, Mode


@runtime_checkable
class AgentDriver(Protocol):
    def events(self) -> AsyncIterator: ...

    async def submit_approval(self, request_id: str, action: ApprovalAction) -> None: ...

    async def whisper(self, text: str) -> None: ...

    async def set_mode(self, mode: Mode) -> None: ...

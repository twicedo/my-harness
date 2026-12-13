"""Entry point: loom --demo | --session <file.jsonl>"""

from __future__ import annotations

import argparse
import asyncio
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
    parser.add_argument("--demo", action="store_true", help="play the bundled demo session")
    parser.add_argument("--session", metavar="FILE", help="play a scripted JSONL session")
    parser.add_argument("--speed", type=float, default=1.0, help="time compression factor")
    parser.add_argument("--headless", action="store_true", help="replay instantly, no timing")
    args = parser.parse_args(argv)

    path = args.session if args.session else (DEMO_SESSION if args.demo else None)
    if args.headless:
        print(summarize(run_headless(path)))
        return 0
    return asyncio.run(run_live(path, args.speed))


if __name__ == "__main__":
    sys.exit(main())

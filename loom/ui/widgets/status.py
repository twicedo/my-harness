"""STATUS bar: spinner+elapsed, token sparkline, segmented ctx gauge,
+added −removed, mode, checkpoint id.

Spinner/elapsed thresholds (300ms / 3s) are rendering concerns computed
here from wall-clock silence, never stored in state.
"""

from __future__ import annotations

from ...state import AppState
from ..theme import color
from .safe import SafeStatic

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SILENCE_SPINNER_S = 0.3
SILENCE_ELAPSED_S = 3.0

SPARK_CHARS = "▁▂▃▄▅▆▇█"
SEGMENTS = ("sys", "tools", "chat", "files")
SEG_STYLES = {
    "sys": color("system"),
    "tools": color("tool"),
    "chat": color("accent"),
    "files": color("caution"),
}


class StatusBar(SafeStatic):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.frame = 0
        self.last_event_wall: float | None = None
        self.finished = False
        self.paused = False

    def on_mount(self) -> None:
        self.show(AppState())

    def show(self, state: AppState) -> None:
        self.last_render = render_status(
            state,
            frame=self.frame,
            silence_s=self._silence_s(),
            finished=self.finished,
            paused=self.paused,
        )
        self.safe_update(self.last_render)

    def _silence_s(self) -> float | None:
        if self.last_event_wall is None:
            return None
        import time

        return time.monotonic() - self.last_event_wall


def render_status(
    state: AppState,
    frame: int = 0,
    silence_s: float | None = None,
    finished: bool = False,
    paused: bool = False,
) -> str:
    parts = []

    if paused:
        parts.append(f"[{color('caution')}]⏸ paused[/{color('caution')}]")
    elif not finished and silence_s is not None and silence_s > SILENCE_SPINNER_S:
        glyph = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
        parts.append(f"[{color('tool')}]{glyph}[/{color('tool')}]")
    elif finished:
        parts.append(f"[{color('success')}]✓[/{color('success')}]")
    else:
        parts.append(" ")

    if not finished and silence_s is not None and silence_s > SILENCE_ELAPSED_S:
        parts.append(f"[{color('tool')}]think {silence_s:.0f}s[/{color('tool')}]")
    parts.append(f"[dim]{state.session_time:.0f}s[/dim]")

    spark = render_sparkline(state.token_history)
    if spark:
        parts.append(spark)

    gauge = render_context_gauge(state)
    if gauge:
        parts.append(gauge)

    parts.append(f"[green]+{state.added}[/green][red]−{state.removed}[/red]")
    parts.append(f"[bold]{state.mode.upper()}[/bold]")
    if state.checkpoints:
        parts.append(f"[dim]{state.checkpoints[-1].checkpoint_id}[/dim]")
    return " · ".join(parts)


def render_sparkline(history: list[tuple[float, int]], width: int = 16) -> str:
    if len(history) < 2:
        return ""
    values = [v for _, v in history]
    step = max(1, len(values) // width)
    sampled = values[::step][-width:]
    lo, hi = min(sampled), max(sampled)
    rng = max(hi - lo, 1)
    bars = "".join(
        SPARK_CHARS[min((v - lo) * len(SPARK_CHARS) // rng, len(SPARK_CHARS) - 1)]
        for v in sampled
    )
    return f"[{color('tool')}]{bars}[/{color('tool')}] {hi:,}tok"


def render_context_gauge(state: AppState, width: int = 24) -> str:
    ctx = state.context
    if ctx is None:
        return ""
    total = sum(ctx.segments.values()) or 1
    frac = min(ctx.tokens / ctx.budget, 1.0)
    cells = []
    for name in SEGMENTS:
        share = ctx.segments.get(name, 0) / total
        n = round(share * width)
        cells.append((name, n))
    bar = ""
    for name, n in cells:
        style = SEG_STYLES[name] or "white"
        bar += f"[{style}]" + "█" * n + f"[/{style}]"
    pct = f"{frac * 100:.0f}%"

    def abbrev(tokens: int) -> str:
        return f"{tokens / 1000:.1f}k" if tokens >= 1000 else str(tokens)

    legend = " ".join(f"{name[0].upper()}:{abbrev(ctx.segments.get(name, 0))}" for name in SEGMENTS)
    style = color("caution") if frac > 0.8 else color("system")
    return f"{bar} [{style}]ctx {pct}[/{style}] [dim]({legend})[/dim]"

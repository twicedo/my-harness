from loom.ui.widgets.safe import SafeStatic, esc


def test_esc_survives_textual_markup_parser():
    from textual.content import Content

    hostile = [
        "[/dim] closes something",
        "[cyan] colored [/",
        "weird ] [ / [b][/b] [",
        "[dim]nested[/dim]",
    ]
    for raw in hostile:
        Content.from_markup(f"[dim]{esc(raw)}[/dim]")


def test_safe_update_falls_back_to_plain_text():
    pane = SafeStatic("")
    pane.safe_update("[dim]ok[/dim]")
    pane.safe_update("[dim]bad [/dim] stray [/dim]")


def test_all_widget_renderers_survive_hostile_text():
    from loom.events import (
        ApprovalRequestPayload,
        BeatPayload,
        PlanStep,
    )
    from loom.state import AppState, ThreadEntry
    from loom.ui.widgets.lattice import render_lattice
    from loom.ui.widgets.queue import render_queue
    from loom.ui.widgets.thread import render_thread

    hostile = "[/dim] [cyan] [/ "

    state = AppState(started=True)
    state.beats.append(BeatPayload(seq=0, kind="narration", text=hostile, tokens=1))
    state.thread.append(
        ThreadEntry(session_time=1.0, event_id="e1", kind="narration", text=hostile)
    )
    state.plan.append(PlanStep(id="s1", title=hostile, status="active"))
    state.queue.append(
        ApprovalRequestPayload(request_id="a000001", tier=2, tool="Bash", summary=hostile)
    )

    for render in (
        lambda: render_thread(state),
        lambda: render_lattice(state),
        lambda: render_queue(state),
    ):
        render()

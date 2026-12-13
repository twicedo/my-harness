"""T3 destructive approval: full-screen modal, blocks until answered."""

from __future__ import annotations

from typing import ClassVar

from rich.markup import escape
from textual.app import ComposeResult
from textual.screen import ModalScreen

from ...events import ApprovalRequestPayload
from ..theme import color
from .safe import SafeStatic


class ApprovalModal(ModalScreen[str]):
    BINDINGS: ClassVar = [
        ("y", "allow", "allow"),
        ("n", "deny", "deny"),
    ]
    CSS = """
    ApprovalModal {
        align: center middle;
    }
    #modal-box {
        width: 60;
        height: auto;
        border: thick red;
        background: $surface;
        padding: 1 2;
    }
    """

    def __init__(self, request: ApprovalRequestPayload) -> None:
        super().__init__()
        self.request = request

    def compose(self) -> ComposeResult:
        with SafeStatic(id="modal-box"):
            yield SafeStatic(render_modal(self.request), id="modal-text")

    def action_allow(self) -> None:
        self.dismiss("allow")

    def action_deny(self) -> None:
        self.dismiss("deny")


def render_modal(req: ApprovalRequestPayload) -> str:
    lines = [
        f"[{color('error')}]DESTRUCTIVE ACTION — approval required[{color('error')}]",
        "",
        f"tool     : {escape(req.tool)}",
        f"target   : {escape(req.summary)}",
        f"tier     : T{req.tier}",
        f"request  : {escape(req.request_id)}",
        "",
        "[bold]y[/bold] allow   [bold]n[/bold] deny",
    ]
    return "\n".join(lines)

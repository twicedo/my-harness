"""Markup safety helpers: Textual's parser is stricter than rich's.

Textual 8 parses widget content with its own parser (textual.markup) whose
MarkupError is unrelated to rich's, and rich.markup.escape leaves some
sequences (e.g. a bare ``[/``) unescaped. Model/tool text is untrusted, so
escape it with esc() and never let a parse failure kill the event pump.
"""

from __future__ import annotations

from textual.content import Content
from textual.widgets import Static


def esc(text: str) -> str:
    return text.replace("[", "\\[")


class SafeStatic(Static):
    def safe_update(self, content: str) -> None:
        try:
            self.update(content)
        except Exception:  # noqa: BLE001
            self.update(Content(content))

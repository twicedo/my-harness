"""Static that can never crash the pump on markup parsing."""

from __future__ import annotations

from rich.errors import MarkupError
from rich.text import Text
from textual.widgets import Static


class SafeStatic(Static):
    def safe_update(self, content: str) -> None:
        try:
            self.update(content)
        except MarkupError:
            self.update(Text(content))

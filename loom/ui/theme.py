"""Color tokens and degraded-mode flags.

Semantics: green=add/success, red=remove/error, yellow=caution,
cyan=tool calls, dim=system. Meaning is always carried by glyphs too,
never by color alone.
"""

from __future__ import annotations

import os

NO_COLOR = bool(os.environ.get("NO_COLOR"))

TOKENS = {
    "success": "green",
    "error": "red",
    "caution": "yellow",
    "tool": "cyan",
    "system": "dim",
    "accent": "magenta",
    "text": "white",
}

if NO_COLOR:
    TOKENS = {k: "" for k in TOKENS}


def color(name: str) -> str:
    return TOKENS.get(name, "")


MIN_SINGLE_COLUMN = 90
MIN_CHAT_ONLY = 60

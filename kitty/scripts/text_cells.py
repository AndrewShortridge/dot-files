"""Terminal cells: how wide text shows, and text cut or padded to a width. Pure, no I/O, stdlib only.

The one display-width owner for every feature here: the which-key popup (kittens/) and the Workspaces Sidebar.
Widths follow kitty's own: wide and fullwidth characters take two cells; combining marks, format and control
characters none; everything else one.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

ELLIPSIS: Final = "…"
_ZERO_WIDTH_CATEGORIES: Final = frozenset({"Mn", "Me", "Mc", "Cf", "Cc"})
_SGR: Final = re.compile(r"\x1b\[[0-9;]*m")


def char_width(char: str) -> int:
    """Terminal cells `char` takes."""
    if unicodedata.category(char) in _ZERO_WIDTH_CATEGORIES:
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def cell_width(text: str) -> int:
    """Terminal cells `text` takes."""
    return sum(char_width(char) for char in text)


def strip_sgr(text: str) -> str:
    """`text` without its SGR (colour and style) escapes."""
    return _SGR.sub("", text)


def visible_width(text: str) -> int:
    """Terminal cells `text` takes, its SGR escapes left out."""
    return cell_width(strip_sgr(text))


def truncate(text: str, width: int) -> str:
    """`text` when it fits in `width` cells, else its longest prefix that fits with `…` after it ("" for no room)."""
    if cell_width(text) <= width:
        return text
    if width <= 0:
        return ""
    used = 0
    for end, char in enumerate(text):
        used += char_width(char)
        if used > width - 1:
            return text[:end] + ELLIPSIS
    return text


def pad(text: str, width: int) -> str:
    """`text` with spaces after it up to `width` cells (unchanged when already that wide)."""
    return text + " " * (width - cell_width(text))


def fit(text: str, width: int) -> str:
    """`text` cut with `…` or padded with spaces to exactly `width` cells."""
    return pad(truncate(text, width), width)

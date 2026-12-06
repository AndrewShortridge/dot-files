"""Terminal cells: how wide text shows, and text cut or padded to an exact width. Pure, no I/O."""

from __future__ import annotations

import unicodedata
from typing import Final

_ELLIPSIS: Final = "…"
_ZERO_WIDTH_CATEGORIES: Final = frozenset({"Mn", "Me", "Cf"})


def cell_width(text: str) -> int:
    """Terminal cells `text` takes: wide and fullwidth characters take two, combining marks none."""
    return sum(_char_width(char) for char in text)


def fit(text: str, width: int) -> str:
    """`text` padded with spaces, or cut with `…`, to exactly `width` cells."""
    if cell_width(text) > width:
        text = _cut(text, width - 1) + _ELLIPSIS if width > 0 else ""
    return text + " " * (width - cell_width(text))


def _cut(text: str, width: int) -> str:
    """The longest prefix of `text` that fits in `width` cells."""
    used = 0
    for end, char in enumerate(text):
        used += _char_width(char)
        if used > width:
            return text[:end]
    return text


def _char_width(char: str) -> int:
    if unicodedata.category(char) in _ZERO_WIDTH_CATEGORIES:
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1

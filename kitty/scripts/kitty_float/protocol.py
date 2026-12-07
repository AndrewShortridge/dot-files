"""How a floating window's program learns where it may grow, asks for its box size, and asks kitty to run an action.

The host puts the largest placeable box in the program's environment (`AREA_ENV`, read with `parse`). The program
writes `request(size)` to its terminal: a kitty user var that kitty hands to the window's watchers, where the host
reads it with `parse`. No remote-control round trip, so a resize costs one escape sequence.

A program that picks a kitty action writes `run_request(action)` the same way; the float's launcher
(kitty_float.runner) runs it against the window the float opened over, once the float has closed.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Final

BOX_VAR: Final = "kitty_float_box"
AREA_ENV: Final = "KITTY_FLOAT_AREA"
RUN_VAR: Final = "kitty_float_run"


@dataclass(frozen=True, slots=True)
class BoxSize:
    """The box's size in cells; both at least 1."""

    columns: int
    lines: int

    def clamped(self, limit: BoxSize) -> BoxSize:
        """This size cut down to fit within `limit`."""
        return BoxSize(min(self.columns, limit.columns), min(self.lines, limit.lines))


def value(size: BoxSize) -> str:
    """`size` as `<columns>x<lines>`, the form `parse` reads."""
    return f"{size.columns}x{size.lines}"


def request(size: BoxSize) -> str:
    """The OSC 1337 SetUserVar escape asking the float host for `size`."""
    return _set_user_var(BOX_VAR, value(size))


def run_request(action: str) -> str:
    """The OSC 1337 SetUserVar escape asking the float's launcher to run kitty action `action` (with its arguments)."""
    return _set_user_var(RUN_VAR, action)


def _set_user_var(name: str, text: str) -> str:
    encoded = base64.b64encode(text.encode()).decode("ascii")
    return f"\x1b]1337;SetUserVar={name}={encoded}\x07"


def parse(text: str) -> BoxSize | None:
    """The size in a `<columns>x<lines>` string (a decoded `BOX_VAR` value or `AREA_ENV`), None if it is not one."""
    columns, sep, lines = text.partition("x")
    if not (sep and columns.isdecimal() and lines.isdecimal()):
        return None
    size = BoxSize(int(columns), int(lines))
    return size if size.columns >= 1 and size.lines >= 1 else None

"""No-UI kitten for the live float tests: floats a program over the window kitty ran it against, through the float host.

  kitten stub_float_kitten.py PROGRAM [ARGS...]

The float host (kitty_float.host) claims the window's tab for a float whose kind is the program's command line, then
opens it as an overlay that stays hidden until the program asks for a box (kitty_float.protocol): the same program
again over an open one closes it instead, as a Picker's key does. Anything raised shows in kitty's error window.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from kitty_float.host import FloatBoss

TITLE: Final = "stub float failed"


def main(args: list[str]) -> None:
    """Required by kitty's kitten loader; never called for a no-UI kitten."""


def handle_result(args: list[str], answer: None, target_window_id: int, boss: FloatBoss) -> None:
    scripts = str(Path(main.__code__.co_filename).resolve().parents[2])
    sys.path.insert(0, scripts)
    try:
        from kitty_float import host
    finally:
        sys.path.remove(scripts)
    argv = args[1:]
    internals = host.load_internals()

    def open_over(window_id: int) -> None:
        kind = host.Kind(" ".join(argv), open_over, gives_way_to_leader_chord=True)
        claimed = host.claim(boss, window_id, kind, TITLE)
        if claimed is not None:
            _ = host.open_float(boss, claimed, argv, internals, TITLE)

    try:
        open_over(target_window_id)
    except Exception:  # a key map has no output: kitty's error window is where a failure shows
        boss.show_error(TITLE, traceback.format_exc())


handle_result.__dict__["no_ui"] = True

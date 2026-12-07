"""kitty global watcher (kitty.conf `watcher`): warms the Command palette up as kitty starts.

kitty calls `on_load` once per process, as it creates its first window, so the
warm-up runs from a zero-delay timer on the next main-loop tick, once kitty's
options and keymap are in place. It builds the Command table the way an open
does (picker_kitten.warm_up): the first open after a start then pays the warm
launcher, which reuses that table (about 1 ms), not the cold one (the
launcher's imports and kitty's palette data code, 46-53 ms measured inside
kitty). Drawers warm up too: the palette opens there as well. Failures show
in kitty's error window.

kitty runs this file with runpy in its own process, so it adds its own
directory to sys.path, once (another watcher may have already), to import
picker_kitten.
"""

from __future__ import annotations

import importlib
import os
import sys
from typing import TYPE_CHECKING, cast

sys.path.extend({os.path.dirname(os.path.abspath(__file__))}.difference(sys.path))

import picker_kitten

if TYPE_CHECKING:
    from kitty_float.host import AddTimer
    from pickers.source import PickerBoss


def on_load(boss: PickerBoss, _data: object) -> None:
    add_timer = cast("AddTimer", importlib.import_module("kitty.fast_data_types").add_timer)
    add_timer(lambda _timer_id: picker_kitten.warm_up(boss), 0, False)

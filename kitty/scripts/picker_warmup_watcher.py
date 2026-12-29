"""kitty global watcher (kitty.conf `watcher`): warms the Command palette and the Leader chord up as kitty starts.

kitty calls `on_load` once per process, as it creates its first window, so the
warm-ups run from a zero-delay timer on the next main-loop tick, once kitty's
options and keymap are in place, the Command palette's first:

- It builds the Command table the way an open does (picker_kitten.warm_up):
  the first open after a start then pays the warm launcher, which reuses that
  table (about 1 ms), not the cold one (the launcher's imports and kitty's
  palette data code, 46-53 ms measured inside kitty).
- It builds the Leader chord's mode from the Chord spec the way a press does
  (LeaderChordKitten.warm_up in leader_chord.launcher, loaded with the
  kitten's APP and CODE as a press loads it): the first press after a start
  then pushes that mode, about 1 ms of kitty's main thread as any later
  press, not the launcher's imports and the Chord spec's load and build
  (about 70 ms measured inside kitty). It takes about 60-90 ms of kitty's
  main thread itself. A config reload or a Chord spec edit still builds the
  mode again on the next press.

Drawers warm up too: each Drawer is a kitty of its own that loads kitty.conf.
The Leader chord's kitten is imported in the timer, after the Command
palette's warm-up, so a failure to import it, like any failure of its
warm-up, shows in kitty's error window as "Leader chord warm-up failed" and
leaves the Command palette's warm-up to run. kitty only logs a failure of
this file's own imports (picker_kitten's) and then runs neither warm-up. A
failed warm-up leaves the first open or press to build as it would without
it.

kitty runs this file with runpy in its own process, so it adds its own
directory to sys.path, once (another watcher may have already), to import
picker_kitten, and leader_chord_kitten from the timer. The Leader chord's
warm-up takes the kitten's path from that import (its __file__), so the
press finds the warm-up's build only while kitty.conf names this watcher and
the ctrl+space map from the same directory.
"""

from __future__ import annotations

import importlib
import os
import sys
import traceback
from typing import TYPE_CHECKING, Final, cast

sys.path.extend({os.path.dirname(os.path.abspath(__file__))}.difference(sys.path))

import picker_kitten
from kitten_loading import current_app

if TYPE_CHECKING:
    from kitty_float.host import AddTimer
    from leader_chord.launcher import LeaderChordKitten
    from pickers.source import PickerBoss


def on_load(boss: PickerBoss, _data: object) -> None:
    add_timer = cast("AddTimer", importlib.import_module("kitty.fast_data_types").add_timer)
    add_timer(lambda _timer_id: _warm_up(boss), 0, False)


_LEADER_CHORD_TITLE: Final = "Leader chord warm-up failed"


def _warm_up(boss: PickerBoss) -> None:
    """Both warm-ups, the Command palette's first; each shows its own failures."""
    picker_kitten.warm_up(boss)
    try:  # here, not at the top: kitty only logs a failure of this file's own imports (launch.py:607-616)
        import leader_chord_kitten
    except Exception:  # whatever it raises as it loads, shown as kitten_loading.current_app shows a load failure
        boss.show_error(_LEADER_CHORD_TITLE, traceback.format_exc())
        return
    launcher = current_app(leader_chord_kitten.APP, leader_chord_kitten.CODE, boss, _LEADER_CHORD_TITLE)
    if launcher is not None:
        kitten = cast("type[LeaderChordKitten]", launcher.LeaderChordKitten)
        kitten(leader_chord_kitten.MODE_NAME, leader_chord_kitten.LEADER_KEY, _LEADER_CHORD_TITLE).warm_up(
            boss, leader_chord_kitten.__file__
        )

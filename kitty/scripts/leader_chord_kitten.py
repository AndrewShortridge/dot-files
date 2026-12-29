"""Leader chord kitten: the launcher (leader_chord.launcher), on kitty.conf's ctrl+space map.

A no-UI kitten, loaded as kitten_loading says; its arguments are leader_chord.kitten_arguments'. kitty compiles this
file afresh on every key, so it holds only what must be here (test_leader_chord_kitten.KittenBudgetTest): the
launcher's code, the mode and the Leader key, which the start-up warm-up also reads off this file
(scripts/picker_warmup_watcher.py), and it takes the mode off kitty's stack when the launcher fails to load or a call
fails, so kitty never goes on reading keys into a mode nothing answers. kitty's error window says why.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Final, cast

from kitten_loading import current_app, no_ui
from kitten_loading import main as main

if TYPE_CHECKING:
    from kitty_float.runner import ActionBoss
    from leader_chord.launcher import LeaderChordKitten

APP: Final = "leader_chord.launcher"
CODE: Final = ("leader_chord", "kitty_float")
"""The packages beside this file that the launcher is built from."""
_ERROR_TITLE: Final = "Leader chord failed"
LEADER_KEY: Final = "ctrl+space"
"""The key that starts the chord, which ends it when pressed again: kitty.conf maps ctrl+space to this kitten."""
MODE_NAME: Final = "leader_chord"


@no_ui
def handle_result(args: list[str], answer: None, target_window_id: int, boss: ActionBoss) -> None:
    started = time.monotonic_ns() if os.environ.get("KITTY_PICKER_TRACE") == "1" else None
    launcher = current_app(APP, CODE, boss, _ERROR_TITLE)
    ran = False
    try:  # whatever the launcher raises still ends the mode, then reaches kitty's error window
        if launcher is not None:
            kitten = cast("type[LeaderChordKitten]", launcher.LeaderChordKitten)
            ran = kitten(MODE_NAME, LEADER_KEY, _ERROR_TITLE).call(boss, target_window_id, args, started)
    finally:
        if not ran:
            _end_mode(boss)


def _end_mode(boss: object) -> None:
    """Take the mode off kitty's stack without the launcher."""
    pop_if_is: object = getattr(getattr(boss, "mappings", None), "pop_keyboard_mode_if_is", None)
    if callable(pop_if_is):
        cast("Callable[[str], object]", pop_if_is)(MODE_NAME)

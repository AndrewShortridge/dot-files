"""Picker kitten: opens a Picker over the active window, floating at the top-centre of the tab (pickers.launcher).

A no-UI kitten, loaded as kitten_loading says, with `args` = [kitten path,
Picker source name]: `commands` for the Command palette, `workspaces` for the
Workspace picker, `windows` for the Window picker, `tabs` for the Tab picker,
`agents` for the Agent picker, `sessions` for the Session picker,
`load-session` for its load mode; or `next-waiting-agent`, which runs Next
waiting agent (pickers.next_waiting_agent) from the same launcher copy and
opens the Agent picker only when no other Agent waits.
The launcher shows its own failures in kitty's error window; this shows the
rest there too: a missing kitty internal as its message, anything else as its
traceback.

While kitty runs with KITTY_PICKER_TRACE=1 in its environment, the handler
stamps its start (time.monotonic_ns) for the open's trace; otherwise it reads
no clock. `warm_up` is the start-up warm-up's entry
(scripts/picker_warmup_watcher.py).
"""

from __future__ import annotations

import os
import time
import traceback
from collections.abc import Callable, Sequence
from types import ModuleType
from typing import TYPE_CHECKING, Final, cast

from kitten_loading import current_app, no_ui
from kitten_loading import main as main

if TYPE_CHECKING:
    from pickers.source import PickerBoss

    OpenInKitty = Callable[[PickerBoss, int, Sequence[str], str, int | None], None]

_APP: Final = "pickers.launcher"
_CODE: Final = ("pickers", "kitty_float", "chord_keys", "kitty_workspaces", "kitty_remote")
"""The packages and modules beside this file that the launcher is built from; the Workspace, Window and Tab pickers reuse
the Workspaces package and its remote-control client read-only."""
_ERROR_TITLE: Final = "Picker failed"
_WARM_UP_TITLE: Final = "Command palette warm-up failed"
_TRACE: Final = "KITTY_PICKER_TRACE"
"""The environment variable that turns the trace on when it is `1`; read from kitty's own environment."""


@no_ui
def handle_result(args: list[str], answer: None, target_window_id: int, boss: PickerBoss) -> None:
    started = time.monotonic_ns() if os.environ.get(_TRACE) == "1" else None
    _shown(
        boss,
        _ERROR_TITLE,
        lambda launcher: cast("OpenInKitty", launcher.open_in_kitty)(
            boss, target_window_id, args[1:], _ERROR_TITLE, started
        ),
    )


def warm_up(boss: PickerBoss) -> None:
    """Build the Command palette once without opening it, loading the launcher the way an open does, so the open
    reuses that copy (kitten_loading.current_app) and pays the warm build; failures show in kitty's error window."""
    _shown(boss, _WARM_UP_TITLE, lambda launcher: cast("Callable[[], None]", launcher.warm_up)())


def _shown(boss: PickerBoss, title: str, call: Callable[[ModuleType], None]) -> None:
    """Run `call` on the launcher as it is on disk; its failures show in kitty's error window under `title`."""
    launcher = current_app(_APP, _CODE, boss, title)
    if launcher is None:
        return
    internals_missing = cast("type[Exception]", launcher.KittyInternalsMissing)
    try:
        call(launcher)
    except internals_missing as error:
        boss.show_error(title, str(error))
    except Exception:  # shown, since neither a key map nor a watcher has output
        boss.show_error(title, traceback.format_exc())

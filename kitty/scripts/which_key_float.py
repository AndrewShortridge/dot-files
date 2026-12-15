"""Float kitten: opens a program in an overlay that floats as a box at the bottom-right of the tab (kitty_float.host).

A no-UI kitten, loaded as kitten_loading says, with `args` = [kitten path,
*program argv]. The program starts hidden in an overlay over the active window
and shows once it asks for a box size (kitty_float.protocol). The kitty action
it asks to run runs against that window once the overlay has closed
(kitty_float.runner). Failures show in kitty's error window: a missing kitty
internal as its message, anything else as its traceback.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Final, cast

from kitten_loading import current_app, no_ui
from kitten_loading import main as main

if TYPE_CHECKING:
    from kitty_float.runner import ActionBoss

    OpenInKitty = Callable[[ActionBoss, int, Sequence[str], str], None]

_APP: Final = "kitty_float.runner"
_CODE: Final = ("kitty_float",)
"""The packages beside this file that the float host is built from."""
_ERROR_TITLE: Final = "which-key float failed"


@no_ui
def handle_result(args: list[str], answer: None, target_window_id: int, boss: ActionBoss) -> None:
    runner = current_app(_APP, _CODE, boss, _ERROR_TITLE)
    if runner is None:
        return
    internals_missing = cast("type[Exception]", runner.KittyInternalsMissing)
    try:
        cast("OpenInKitty", runner.open_in_kitty)(boss, target_window_id, args[1:], _ERROR_TITLE)
    except internals_missing as error:
        boss.show_error(_ERROR_TITLE, str(error))
    except Exception:  # the launch failing: shown, since a key map has no output
        boss.show_error(_ERROR_TITLE, traceback.format_exc())

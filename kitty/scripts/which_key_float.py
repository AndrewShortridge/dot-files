"""Float kitten: opens a program in an overlay that floats as a box at the bottom-right of the tab (kitty_float.host).

A no-UI kitten, loaded as kitten_loading says, with `args` = [kitten path,
*program argv]. The program starts hidden in an overlay over the active window
and shows once it asks for a box size (kitty_float.protocol). Failures show in
kitty's error window: a missing kitty internal as its message, anything else
as its traceback.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Final, cast

from kitten_loading import current_app, no_ui
from kitten_loading import main as main

if TYPE_CHECKING:
    from kitty_float.host import FloatBoss

    OpenInKitty = Callable[[FloatBoss, int, Sequence[str], str], object]

_APP: Final = "kitty_float.host"
_CODE: Final = ("kitty_float",)
"""The packages beside this file that the float host is built from."""
_ERROR_TITLE: Final = "which-key float failed"


@no_ui
def handle_result(args: list[str], answer: None, target_window_id: int, boss: FloatBoss) -> None:
    host = current_app(_APP, _CODE, boss, _ERROR_TITLE)
    if host is None:
        return
    internals_missing = cast("type[Exception]", host.KittyInternalsMissing)
    try:
        cast("OpenInKitty", host.open_in_kitty)(boss, target_window_id, args[1:], _ERROR_TITLE)
    except internals_missing as error:
        boss.show_error(_ERROR_TITLE, str(error))
    except Exception:  # the launch failing: shown, since a key map has no output
        boss.show_error(_ERROR_TITLE, traceback.format_exc())

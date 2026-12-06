"""Workspace kitten entry point, run inside kitty's process; its logic lives in kitty_workspaces.kitten_app.

  map <keys> kitten /home/andrew/.config/kitty/scripts/workspace_kitten.py <subcommand>

A no-UI kitten, loaded as kitten_loading says: each run takes kitten_app from
the code on disk. The watchers keep the modules they started with; a kitty
restart picks up changes to them.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Final, cast

from kitten_loading import current_app, no_ui
from kitten_loading import main as main

if TYPE_CHECKING:
    from kitty_workspaces.kitten_app import KittenBoss

_APP: Final = "kitty_workspaces.kitten_app"
_CODE: Final = ("kitty_workspaces", "kitty_remote", "text_cells")
"""The packages and modules beside this file that kitten_app is built from."""
_LOAD_ERROR_TITLE: Final = "Workspace kitten failed to load"


@no_ui
def handle_result(args: list[str], answer: None, target_window_id: int, boss: KittenBoss) -> None:
    app = current_app(_APP, _CODE, boss, _LOAD_ERROR_TITLE)
    if app is not None:
        cast("Callable[[Sequence[str], KittenBoss], None]", app.main)(args[1:], boss)

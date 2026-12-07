"""kitty global watcher (kitty.conf `watcher`): shows the Sidebar in the first OS window when kitty starts.

kitty calls `on_load` once per process, as it creates its first window but
before any OS window exists, so the Sidebar is shown from a zero-delay timer
on the next main-loop tick. Later OS windows get no Sidebar of their own.
Drawers (quick-access panel kitties) load kitty.conf too and never get one.

The Main kitty resuming its Workspaces from a snapshot index places the
Sidebar itself, in the OS window that held it (kitty_workspaces.snapshot_pass),
so this rule then stands aside. The refresh watcher decides that in its own
`on_load`, which kitty runs, like this one, before any timer fires.

kitty runs this file with runpy in its own process, so it adds its own
directory to sys.path, once (the refresh watcher may have already), to import
kitty_workspaces.
"""

from __future__ import annotations

import importlib
import os
import sys
from collections.abc import Callable

sys.path.extend({os.path.dirname(os.path.abspath(__file__))}.difference(sys.path))

from kitty_workspaces import sidebar_dock
from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.snapshot_pass import restore_places_sidebar
from kitty_workspaces.transports import BossTransport, RemoteControlBoss

# kitty.fast_data_types.add_timer(callback(timer_id), interval_s, repeats) -> timer_id
AddTimer = Callable[[Callable[[int | None], None], float, bool], int]


def on_load(boss: RemoteControlBoss, _data: object) -> None:
    is_panel_kitten: Callable[[], bool] = importlib.import_module("kitty.main").is_panel_kitten
    add_timer: AddTimer = importlib.import_module("kitty.fast_data_types").add_timer
    workspaces = KittyWorkspaces(BossTransport(boss))
    schedule_sidebar(
        lambda: sidebar_dock.show(workspaces),
        is_drawer=is_panel_kitten(),
        add_timer=add_timer,
        restore_places_sidebar=restore_places_sidebar,
    )


def schedule_sidebar(
    show_sidebar: Callable[[], None],
    *,
    is_drawer: bool,
    add_timer: AddTimer,
    restore_places_sidebar: Callable[[], bool],
) -> None:
    """Show the Sidebar once, on the next main-loop tick, unless this kitty is a Drawer or its restore places it."""
    if is_drawer:
        return

    def show(_timer_id: int | None) -> None:
        if not restore_places_sidebar():
            show_sidebar()

    add_timer(show, 0, False)

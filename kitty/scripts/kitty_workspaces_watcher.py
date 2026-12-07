"""kitty global watcher (kitty.conf `watcher`): pushes this kitty's Sidebar its rows, and in the Main kitty keeps the Workspace snapshots.

kitty has no tab or session events: switching Workspace, opening or closing a
tab and renaming one all surface as `on_tab_bar_dirty`. In every kitty each
one arms the row step's short burst timer, after which the Sidebar gets the
rows of its OS window (kitty_workspaces.sidebar_push); without a Sidebar
nothing is sent.

At load, a plain kitty that takes the Main kitty lock becomes the Main kitty
(kitty_workspaces.snapshot_pass): on the next main-loop tick it resumes the
Workspaces of its snapshots, then its events feed the change tracker: tab-bar
changes, directories and command lines reported through shell integration,
and a confirmed quit, which runs one last pass at once. Every other kitty
(a second kitty, a Drawer, a kitty started with a session or a program)
keeps no snapshots.

In every kitty, `on_focus_change` feeds Workspace recency
(kitty_workspaces_recency.PROCESS_RECENCY, which the Workspace kitten's `last`
reads) with the focused window's Workspace; in the Main kitty it goes through
the change tracker, so the next pass saves it in the snapshot index.

kitty runs this file with runpy in its own process, so it adds its own
directory to sys.path, once (the Sidebar autostart watcher may have already),
to import kitty_workspaces. kitty catches exceptions from neither
`on_tab_bar_dirty` nor its timers, so every entry point catches and prints.
"""

from __future__ import annotations

import os
import sys
import traceback
from collections.abc import Mapping

sys.path.extend({os.path.dirname(os.path.abspath(__file__))}.difference(sys.path))

from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import KittyWindowRef, focused_workspace
from kitty_workspaces.sidebar_push import RowPasses, SidebarRows, start_rows
from kitty_workspaces.snapshot_pass import MainKitty, start
from kitty_workspaces.transports import RemoteControlBoss
from kitty_workspaces_recency import PROCESS_RECENCY

# This module runs inside the kitty process whose Sidebar it pushes rows to.
_ROWS = SidebarRows(os.getuid(), os.getpid())
_main_kitty: MainKitty | None = None
"""This kitty as the Main kitty; None in every other kitty."""
_row_passes: RowPasses | None = None
"""This kitty's row step; None only when it could not start."""
_reads_focus = True
"""False once kitty_objects reported that kitty's internals moved; Workspace recency then stops."""


def on_load(boss: RemoteControlBoss, _data: object) -> None:
    global _main_kitty, _row_passes
    try:
        _main_kitty = start(boss, recency=PROCESS_RECENCY)
    except Exception:
        traceback.print_exc()
    try:
        _row_passes = start_rows(boss, _ROWS)
    except Exception:
        traceback.print_exc()


def on_tab_bar_dirty(_boss: object, _window: object, _data: object) -> None:
    # kitty does not catch on_tab_bar_dirty's exceptions: they would break whatever kitty code marked the tab bar dirty.
    try:
        if _row_passes is not None:
            _row_passes.burst.changed()
        if _main_kitty is not None:
            _main_kitty.keeper.tracker.tab_bar_changed()
    except Exception:
        traceback.print_exc()


def on_focus_change(_boss: object, window: object, data: Mapping[str, object]) -> None:
    global _reads_focus
    if not _reads_focus or data.get("focused") is not True:
        return
    try:
        name = focused_workspace(window)
        if _main_kitty is not None:
            _main_kitty.keeper.tracker.workspace_focused(name)
        else:
            PROCESS_RECENCY.activated(name)
    except KittyInternalsChanged:
        _reads_focus = False  # kitty_objects already wrote the reason to kitty's stderr, once
    except Exception:
        traceback.print_exc()


def on_cwd_change(_boss: object, window: KittyWindowRef, data: Mapping[str, object]) -> None:
    try:
        cwd = data.get("cwd")
        if _main_kitty is not None and isinstance(cwd, str):
            _main_kitty.keeper.tracker.cwd_reported(window.id, cwd)
    except Exception:
        traceback.print_exc()


def on_cmd_startstop(_boss: object, window: KittyWindowRef, data: Mapping[str, object]) -> None:
    try:
        if _main_kitty is None:
            return
        cmdline = data.get("cmdline")
        if data.get("is_start") is True and isinstance(cmdline, str):
            _main_kitty.keeper.tracker.command_started(window.id, cmdline)
        else:
            _main_kitty.keeper.tracker.command_stopped(window.id)
    except Exception:
        traceback.print_exc()


def on_quit(_boss: object, _window: object, data: Mapping[str, object]) -> None:
    try:
        if _main_kitty is not None and data.get("confirmed") is True:
            _main_kitty.keeper.tracker.quit_confirmed()
    except Exception:
        traceback.print_exc()

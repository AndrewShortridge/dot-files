"""kitty global watcher (kitty.conf `watcher`): pushes this kitty's Sidebar its rows, and in the Main kitty keeps the Workspace snapshots.

kitty has no tab or session events: switching Workspace, opening or closing a
tab and renaming one all surface as `on_tab_bar_dirty`. In every kitty each
one arms the row step's short burst timer, after which the Sidebar gets the
rows of its OS window (kitty_workspaces.sidebar_push); without a Sidebar
nothing is sent. Each row says whether its Workspace is Ad-hoc, from the
recipe names the row step keeps (kitty_workspaces_recipes.PROCESS_RECIPES,
which the Workspace kitten tells when it saves a recipe).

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

In every kitty, the directories and command lines shells report through
shell integration are stored per window (kitty_workspaces_reports, read by
the Workspace kitten's `save-recipe` as well as by the pass) until the window
closes; in the Main kitty they go through the change tracker, which also
marks the window's Workspace changed.

In every kitty, each change of a window's program status records, kitty's
own clears included (`on_program_status_change`), goes to the Agent table
(kitty_workspaces_agents.PROCESS_AGENTS, ADR-0006), stamped with the time
it was told (kitty_workspaces_agents.agent_clock), and a closed window
leaves it (`on_close`): kitty tells no change for a window that closes. The
handler updates the table first and starts no process. kitty marks the tab
bar dirty right after, which runs the row step, so the Sidebar shows each
Workspace's agent mark. Then, only when the window's Agent state changed,
the change goes to the waiting notification (NOTIFICATIONS, started at
load; kitty_workspaces.waiting_notification): an Agent that starts waiting
while its OS window is not focused raises one desktop notification through
kitty's notification manager. That alone reads more of the window (its OS
window, then its tab), and its failures never reach the table. The table
holds the id of the notification up, and hands it back with the window's
next change of state, which withdraws or replaces it, or on close, when it
is withdrawn (NOTIFICATIONS.withdraw). A click on
the notification goes to its Agent through the go-to port, the Window
picker's way of going to a window (pickers.windows.notification_go_to).

In a kitty that shows a Sidebar, a directory reported (`on_cwd_change`), a
command finishing (`on_cmd_startstop`) and focus moving (`on_focus_change`,
for the window left and the window entered) touch the Workspace repo of the
window concerned, which re-reads its Repo status
(kitty_workspaces.workspace_repos); a directory or focus change always runs
the row step, a finished command only when the rows may show otherwise: a
Repo status changed, or the window's directory or the window itself (a
row's active window) now resolves to another repository or none. In a
kitty without a Sidebar they do nothing more. A Sidebar that starts
listening for pushes sets a user var (`on_set_user_var`), which runs the
row step and sends the rows even if they repeat the last push. nvim with
the save hook (scripts/repo-status-nvim-hook.lua) sets the user var
`repo_touched` to the directory of each file it saves and of each git
command fugitive runs, then clears it: the shown Workspace repo that
directory is in is touched, the row step running only when a Repo status
changed; any other directory and the clearing are ignored.

Each touch also schedules a dirty check, `git status` spawned as a child of
kitty's process (ADR-0005) and collected on the row step's own main-loop
timer, never waited on. Hiding the Sidebar kills the running checks, and so
does kitty's exit, however it comes: the `atexit` hook registered at load
runs on the quit action, on the last window closing and on SIGTERM, where
`on_quit` covers only the first.

kitty runs this file with runpy in its own process (once: a reload of kitty's
config does not run it again), so it adds its own
directory to sys.path, once (the Sidebar autostart watcher may have already),
to import kitty_workspaces. kitty catches exceptions from neither
`on_tab_bar_dirty` nor its timers, so every entry point catches and prints.
"""

from __future__ import annotations

import atexit
import os
import sys
import traceback
from collections.abc import Mapping
from typing import TYPE_CHECKING, Final

sys.path.extend({os.path.dirname(os.path.abspath(__file__))}.difference(sys.path))

from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import KittyWindowRef, focused_workspace
from kitty_workspaces.nudge import LISTENING_VAR
from kitty_workspaces.sidebar_push import RowPasses, start_rows, this_kittys_rows
from kitty_workspaces.snapshot_pass import MainKitty, start
from kitty_workspaces.transports import RemoteControlBoss
from kitty_workspaces.waiting_notification import WaitingNotifications
from kitty_workspaces.workspace_repos import REPO_TOUCHED_VAR
from kitty_workspaces_agents import PROCESS_AGENTS, agent_clock
from kitty_workspaces_recency import PROCESS_RECENCY
from kitty_workspaces_reports import PROCESS_REPORTS
from pickers.windows import notification_go_to

if TYPE_CHECKING:
    from kitty_workspaces.change_tracker import ChangeTracker
    from kitty_workspaces_reports import WindowReportStore

_main_kitty: MainKitty | None = None
"""This kitty as the Main kitty; None in every other kitty."""
_row_passes: RowPasses | None = None
"""This kitty's row step; None only when it could not start."""
_reads_focus = True
"""False once kitty_objects reported that kitty's internals moved; Workspace recency then stops."""
NOTIFICATIONS: Final = WaitingNotifications()
"""This kitty's waiting notification: started at load, told each change of Agent state."""


def on_load(boss: RemoteControlBoss, _data: object) -> None:
    global _main_kitty, _row_passes
    try:
        _main_kitty = start(boss, recency=PROCESS_RECENCY, reports=PROCESS_REPORTS)
    except Exception:
        traceback.print_exc()
    try:
        rows = this_kittys_rows(boss)
        _row_passes = start_rows(boss, rows)
        atexit.register(rows.repos.close)
    except Exception:
        traceback.print_exc()
    try:
        NOTIFICATIONS.start(boss, notification_go_to(boss))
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
    _touch_repo(window, always_push=True)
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


def _reports() -> ChangeTracker | WindowReportStore:
    """Where a shell-integration report goes: the Main kitty's change tracker, else this kitty's report store."""
    return PROCESS_REPORTS if _main_kitty is None else _main_kitty.keeper.tracker


def _touch_repo(window: object, *, always_push: bool) -> None:
    """Touch the Workspace repo of the kitty Window `window`, while this kitty shows a Sidebar."""
    try:
        if _row_passes is not None:
            _row_passes.window_touched(window, always_push=always_push)
    except Exception:
        traceback.print_exc()


def on_cwd_change(_boss: object, window: KittyWindowRef, data: Mapping[str, object]) -> None:
    try:
        cwd = data.get("cwd")
        if isinstance(cwd, str):
            _reports().cwd_reported(window.id, cwd)
    except Exception:
        traceback.print_exc()
    _touch_repo(window, always_push=True)


def on_cmd_startstop(_boss: object, window: KittyWindowRef, data: Mapping[str, object]) -> None:
    try:
        cmdline = data.get("cmdline")
        if data.get("is_start") is True and isinstance(cmdline, str):
            _reports().command_started(window.id, cmdline)
        else:
            _reports().command_stopped(window.id)
    except Exception:
        traceback.print_exc()
    if data.get("is_start") is not True:
        _touch_repo(window, always_push=False)


def on_set_user_var(_boss: object, _window: object, data: Mapping[str, object]) -> None:
    try:
        key = data.get("key")
        if _row_passes is None:
            return
        if key == LISTENING_VAR:
            _row_passes.sidebar_listening()
        elif key == REPO_TOUCHED_VAR and isinstance(directory := data.get("value"), str) and directory:
            _row_passes.directory_touched(directory)
    except Exception:
        traceback.print_exc()


def on_program_status_change(_boss: object, window: KittyWindowRef, data: Mapping[str, object]) -> None:
    try:
        change = PROCESS_AGENTS.reported(window.id, data.get("program_status"), agent_clock())
    except Exception:
        traceback.print_exc()
        return
    try:
        if change is not None and (notification := NOTIFICATIONS.changed(window, change)) is not None:
            PROCESS_AGENTS.notified(window.id, notification)
    except Exception:
        traceback.print_exc()


def on_close(_boss: object, window: KittyWindowRef, _data: object) -> None:
    try:
        PROCESS_REPORTS.forget(window.id)
        NOTIFICATIONS.withdraw(PROCESS_AGENTS.closed(window.id))
    except Exception:
        traceback.print_exc()


def on_quit(_boss: object, _window: object, data: Mapping[str, object]) -> None:
    try:
        if _main_kitty is not None and data.get("confirmed") is True:
            _main_kitty.keeper.tracker.quit_confirmed()
    except Exception:
        traceback.print_exc()

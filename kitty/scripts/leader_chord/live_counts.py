"""The live counts the Which-key popup's numbered rows follow, read off kitty's own objects in kitty's process, with no
remote-control query: the tabs the tab bar shows and the Workspaces open in the Target window's OS window.

kitty_counts is the count source the kitten binds to the running kitty (leader_chord.level.CountSource); the level
builder reads it once for each level it builds for the popup, as the popup opens and on each level change while it
shows, never on a press or a key before then, handing it the chord's Target window. It reads the tabs of the Target
window's own OS window (`Boss.os_window_map` at the window's `os_window_id`: the tab manager kitty's `goto_tab N`
jumps through when run against the Target window, Boss.active_tab_manager_with_dispatch), not kitty's active one. A
chord stays pending while kitty acts on another OS window when no focus loss reaches the Target window (a press while
no OS window had focus, or the Leader key's action run by remote control against a window of another OS window), and
the counts must still be the Target window's. With the Target window or its OS window gone, both counts are unknown.

- The tabs: kitty's own `TabManager.tabs_to_be_shown_in_tab_bar` (kitty/tabs.py), what the tab bar draws under
  `tab_bar_filter` and what `goto_tab N` counts through. It counts a plain active tab's visible tabs too, which `ls`
  cannot tell (kitty then also shows the tabs of the Workspace switched to last); it also counts fewer than the tab bar
  shows on a Workspace's tab reached without a switch, and leaves out a plain tab holding a window created in a
  Workspace.
- The Workspaces: the distinct Workspaces of the OS window's tabs, as `g N` numbers them (kitty_workspaces.domain
  `workspace_rows`; the Workspace kitten numbers the OS window kitty acts on, which is the Target window's for a key
  press). The Sidebar, an OS-window dock, and the Drawers, tab docks, are in no tab's window groups, so they decide no
  tab's Workspace.

tab_workspace is a copy of the Workspaces' own rule for a tab's Workspace over kitty's objects
(kitty_workspaces.kitty_objects `_tab_workspace`), held to it, and to the rule `g N` numbers by over `ls`
(kitty_workspaces.kitty_snapshot), by scripts/tests/which_key/test_live_counts.py, which fails when they drift.
It is a copy because the launcher cannot reach the Workspaces' copy safely: kitty_workspaces stays in kitty's process
as the copy the watcher imported at kitty's start or the copy the Workspace kitten last reloaded, so calling it would
count by stale code after a Workspaces edit, and loading it afresh as the popup opens would evict the Workspace kitten's
modules (kitten_loading drops every module of a package it reloads) and cost a cold import of about 41 ms each time
the two alternate. Removing the copy means moving the rule to a module of its own that both the launcher's and the
Workspace kitten's code lists name: one more file stat on every press and chord key. Delete it when that move is made.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Final, Protocol, runtime_checkable

from kitty_float.host import KittyInternalsMissing

from leader_chord.level import UNKNOWN_COUNTS, NumberedCounts

_RELIED_ON_BY: Final = "the Which-key popup's numbered rows (scripts/leader_chord/live_counts.py)"


class _Window(Protocol):
    @property
    def created_in_session_name(self) -> str:
        """The session (Workspace) the window was created in; '' for none."""
        ...


class _Group(Protocol):
    @property
    def windows(self) -> Sequence[_Window]: ...


class _WindowList(Protocol):
    """Mirrors kitty.window_list.WindowList: a tab's windows by layout group, its docks in groups of their own."""

    @property
    def groups(self) -> Sequence[_Group]: ...
    @property
    def active_main_group(self) -> _Group | None: ...


class Tab(Protocol):
    """Mirrors the part of kitty.tabs.Tab a tab's Workspace is read from."""

    @property
    def windows(self) -> _WindowList: ...


@runtime_checkable
class _TabManager(Protocol):
    """Mirrors the part of kitty.tabs.TabManager (one OS window's tabs) the counts read."""

    @property
    def tabs(self) -> Sequence[Tab]: ...
    @property
    def tabs_to_be_shown_in_tab_bar(self) -> Iterable[Tab]: ...


@runtime_checkable
class _CountingBoss(Protocol):
    @property
    def window_id_map(self) -> Mapping[int, object]: ...
    @property
    def os_window_map(self) -> Mapping[int, object]:
        """Each OS window's tabs (kitty.tabs.TabManager), by OS window id."""
        ...


@runtime_checkable
class _TargetWindow(Protocol):
    @property
    def os_window_id(self) -> int: ...


def kitty_counts(boss: object, target_window_id: int) -> NumberedCounts:
    """The tabs the tab bar shows and the Workspaces open in the OS window holding the Target window
    `target_window_id`, whichever OS window kitty acts on; both unknown once that window or its OS window is gone.

    Raises KittyInternalsMissing naming the first of kitty's objects that lacks what this reads.
    """
    if not isinstance(boss, _CountingBoss):
        raise KittyInternalsMissing("Boss.os_window_map", _RELIED_ON_BY)
    window = boss.window_id_map.get(target_window_id)
    if window is None:
        return UNKNOWN_COUNTS
    if not isinstance(window, _TargetWindow):
        raise KittyInternalsMissing("Window.os_window_id", _RELIED_ON_BY)
    tab_manager = boss.os_window_map.get(window.os_window_id)
    if tab_manager is None:
        return UNKNOWN_COUNTS
    if not isinstance(tab_manager, _TabManager):
        raise KittyInternalsMissing("TabManager.tabs_to_be_shown_in_tab_bar", _RELIED_ON_BY)
    workspaces = {workspace for tab in tab_manager.tabs if (workspace := tab_workspace(tab)) is not None}
    return NumberedCounts(sum(1 for _ in tab_manager.tabs_to_be_shown_in_tab_bar), len(workspaces))


def tab_workspace(tab: Tab) -> str | None:
    """The tab's Workspace: the first session among the windows of its active group, else of its groups in order; None
    for none (kitty_workspaces.kitty_objects `_tab_workspace`, the copy this module's docstring explains)."""
    window_list = tab.windows
    active = window_list.active_main_group
    for group in sorted(window_list.groups, key=lambda candidate: candidate is not active):
        for window in group.windows:
            if window.created_in_session_name:
                return window.created_in_session_name
    return None

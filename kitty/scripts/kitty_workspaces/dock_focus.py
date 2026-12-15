"""Sidebar focus: give the Sidebar dock keyboard focus on request and take it back. In-process only.

The Sidebar is launched with `--dock-skip-focus` so clicks and window
navigation never land in it, and kitty has no public way to focus such a dock
or to change the flag later. This module flips the flag on the dock's window
group (kitty 0.51.1: window_list.py `dock_for_window_id`,
`make_previous_group_active`; types.py `DockSpec`). It is the feature's one
use of kitty's dock internals; the only other private APIs in use are the
Sidebar autostart watcher's `kitty.main.is_panel_kitten` and
`kitty.fast_data_types.add_timer`, and the tab and window internals the
Workspace snapshots read (kitty_objects). When a kitty upgrade moves them,
this module (or kitty_objects) raises KittyInternalsChanged, after writing
the reason to kitty's stderr.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from typing import NamedTuple, Protocol


class DockSpec(NamedTuple):
    """Mirrors kitty.types.DockSpec, the immutable spec of a docked window group."""

    edge: str
    size: float
    size_is_percent: bool
    focusable: bool


class DockGroup(Protocol):
    dock: DockSpec


class WindowList(Protocol):
    def dock_for_window_id(self, window_id: int) -> DockGroup | None: ...

    def make_previous_group_active(self) -> None: ...


class KittyTab(Protocol):
    @property
    def windows(self) -> WindowList: ...


class KittyWindow(Protocol):
    @property
    def tabref(self) -> Callable[[], KittyTab | None]: ...


class DockBoss(Protocol):
    """The part of kitty's Boss Sidebar focus uses."""

    @property
    def window_id_map(self) -> Mapping[int, KittyWindow]: ...

    @property
    def active_window(self) -> object: ...

    def set_active_window(self, window: KittyWindow, switch_os_window_if_needed: bool = False) -> object: ...


class KittyInternalsChanged(RuntimeError):
    """kitty no longer has the dock internals Sidebar focus relies on."""


def focus(boss: DockBoss, window_id: int) -> None:
    """Make the dock window `window_id` focusable and focus it, raising its OS window if needed."""
    try:
        window = boss.window_id_map[window_id]
        _set_focusable(window, window_id, focusable=True)
        boss.set_active_window(window, switch_os_window_if_needed=True)
    except AttributeError as error:
        raise _internals_changed(str(error)) from error


def release(boss: DockBoss, window_id: int) -> None:
    """Make the dock window `window_id` unfocusable again; if it had focus, return it to the previous window."""
    try:
        window = boss.window_id_map[window_id]
        had_focus = boss.active_window is window
        tab = _set_focusable(window, window_id, focusable=False)
        if had_focus:
            tab.windows.make_previous_group_active()
    except AttributeError as error:
        raise _internals_changed(str(error)) from error


def _set_focusable(window: KittyWindow, window_id: int, *, focusable: bool) -> KittyTab:
    """Flip the flag on the window's dock group; returns the tab hosting it."""
    tab = window.tabref()
    group = None if tab is None else tab.windows.dock_for_window_id(window_id)
    if tab is None or group is None:
        raise _internals_changed(f"window {window_id} is not found as a dock of its tab")
    group.dock = group.dock._replace(focusable=focusable)
    return tab


def _internals_changed(reason: str) -> KittyInternalsChanged:
    message = f"kitty_workspaces.dock_focus: kitty's dock internals changed ({reason}); Sidebar focus needs updating"
    print(message, file=sys.stderr)
    return KittyInternalsChanged(message)

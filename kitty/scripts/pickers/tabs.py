"""The Tab picker's Picker source: every tab of this kitty, across all Workspaces, in last-focused order.

It reads kitty's tabs in kitty's process, as the Window picker reads its
windows (pickers.windows): every tab of every OS window. A row is the tab's
title, with its Workspace on the right: tab_workspace's rule, the Sidebar's.
kitty keeps no focus time per tab, so a tab was last focused when its most
recently focused window was, docks left out: focusing the Sidebar does not
lift its tab. The most recently focused tab comes first, except the Target
window's tab, which comes last: the top row is the tab you were in before it,
so Enter goes back there. No usage is stored, since tab ids do not survive a
restart; a row's frecency is its place in this order, so equally good matches
keep it.

Running a row goes to the tab's active window as the Window picker goes to a
window (windows.go_to): it focuses the window, raising its tab and OS window,
then switches to the tab's Workspace when that is not the one shown. A tab
whose active window is a dock (the Sidebar, focused) goes to its most
recently focused other window instead. It goes through the window, never
kitty's `set_active_tab`, which only reaches the active OS window's tabs. A
tab closed while the Picker was open fails the run with `tab <id> is gone`,
before anything is focused or switched.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable

from kitty_float.host import KittyInternalsMissing, KittyWindow
from kitty_workspaces.ports import Workspaces

from pickers.protocol import Field, Row
from pickers.source import RELIED_ON_BY, Opening, PickerBoss, RunFailed
from pickers.windows import (
    Focusing,
    ListedTab,
    ListedWindow,
    Listing,
    TabManager,
    focus_order,
    go_to,
    is_dock,
    live_window,
    os_window_workspaces,
    own_windows,
    tab_title,
    workspace_cells,
)
from pickers.workspaces import workspaces_port

TITLE: Final = "Tab picker"
PLACEHOLDER: Final = "Go to a tab…"


@runtime_checkable
class TabFocusing(Focusing, Protocol):
    """kitty's Boss finds a tab by id, and finds and focuses a window."""

    def tab_for_id(self, tab_id: int) -> ListedTab | None:
        """Tab `tab_id`; None once it has closed."""
        ...


@dataclass(frozen=True, slots=True)
class Listed:
    """One tab as the Tab picker lists it."""

    tab_id: int
    title: str
    window_count: int
    """Its windows but the docks."""
    workspace: str | None
    """The tab's Workspace; None when it is in none."""
    shown_workspace: str | None
    """The active Workspace of the tab's OS window: its active tab's."""
    last_focused_at: float
    """When its most recently focused window but the docks got focus; 0 when none ever did."""
    holds_target: bool
    """Whether the Target window is one of its windows."""


def listing(tab_managers: Iterable[TabManager], target_window_id: int) -> tuple[Listed, ...]:
    """Every tab of every OS window, most recently focused first (ties in kitty's order), the Target window's tab
    last."""
    return focus_order(
        (listed for manager in tab_managers for listed in _os_window_listing(manager, target_window_id)),
        lambda listed: listed.holds_target,
    )


def _os_window_listing(manager: TabManager, target_window_id: int) -> Iterator[Listed]:
    workspaces, shown = os_window_workspaces(manager)
    for tab, workspace in zip(manager, workspaces, strict=True):
        windows = tuple(own_windows(tab))
        yield Listed(
            tab.id,
            tab_title(tab),
            len(windows),
            workspace,
            shown,
            max((window.last_focused_at for window in windows), default=0.0),
            any(window.id == target_window_id for window in tab.windows),
        )


def window_to_focus(tab: ListedTab) -> ListedWindow | None:
    """The window going to `tab` focuses: its active window, unless that is a dock (the Sidebar, focused), then its
    most recently focused window but the docks; None when it has none."""
    active = tab.active_window
    if active is not None and not is_dock(tab.windows, active.id):
        return active
    return max(own_windows(tab), key=lambda window: window.last_focused_at, default=None)


def _window_count(count: int) -> str:
    return f"{count} window" if count == 1 else f"{count} windows"


class TabPicker:
    """The Tab picker's rows and how they run: the tabs of `tab_managers` in last-focused order, the Target window's
    tab last; finding a tab and focusing its window goes through `kitty`, switching Workspace through
    `workspaces`."""

    def __init__(
        self, kitty: TabFocusing, workspaces: Workspaces, tab_managers: Iterable[TabManager], target_window_id: int
    ) -> None:
        self._kitty = kitty
        self._workspaces = workspaces
        self._listed = listing(tab_managers, target_window_id)
        self._here = next((listed.workspace for listed in self._listed if listed.holds_target), None)
        """The Target window's Workspace: its tab's."""

    def rows(self) -> tuple[Row, ...]:
        count = len(self._listed)
        return tuple(
            Row(
                listed.title,
                cells=workspace_cells(listed.workspace),
                footer=(Field(f"tab {listed.tab_id}"), Field(_window_count(listed.window_count))),
                frecency=count - place,
            )
            for place, listed in enumerate(self._listed)
        )

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        """Go to the row's tab, switching to its Workspace when that is not the one shown; raises RunFailed when the
        tab has closed."""
        listed = self._listed[row]
        window = self._window_of(listed.tab_id)
        if window is None:
            raise RunFailed(f"tab {listed.tab_id} is gone")
        go_to(self._kitty, self._workspaces, window, listed, self._here)

    def usage_key(self, row: int) -> None:
        """No run is recorded: tab ids do not survive a restart."""

    def _window_of(self, tab_id: int) -> KittyWindow | None:
        """The window going to tab `tab_id` focuses (window_to_focus); None when the tab or that window is gone."""
        tab = self._kitty.tab_for_id(tab_id)
        listed = None if tab is None else window_to_focus(tab)
        return None if listed is None else live_window(self._kitty, listed.id)


def source(opening: Opening) -> TabPicker:
    """The Tab picker over the running kitty's tabs, for the opening's Target window.

    Raises KittyInternalsMissing when kitty's Boss cannot list its tab managers, find or focus a window, find a tab
    or run remote-control commands.
    """
    boss = opening.boss
    if not isinstance(boss, Listing):
        raise KittyInternalsMissing("Boss.all_tab_managers", RELIED_ON_BY)
    tab_managers = boss.all_tab_managers
    if not isinstance(boss, Focusing):
        raise KittyInternalsMissing("Boss.window_id_map/set_active_window", RELIED_ON_BY)
    if not isinstance(boss, TabFocusing):
        raise KittyInternalsMissing("Boss.tab_for_id", RELIED_ON_BY)
    workspaces = workspaces_port(boss)
    return TabPicker(boss, workspaces, tab_managers, opening.target_window_id)

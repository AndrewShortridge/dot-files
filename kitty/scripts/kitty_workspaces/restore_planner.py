"""Restore planner: the steps that resume the Workspaces of a snapshot index at start-up. Pure, no I/O.

kitty opens a Workspace's snapshot in the OS window it acts on, which at
start-up is its one OS window: the first OS window group. So every Workspace
opens there first, the first group's Workspaces in their Workspace order and
then those of later groups, so the first OS window's tabs come back in its
Workspace order. Then each tab that was in a later group moves to that
group's OS window, group by group, in that group's Workspace order: the first
tab moved to a group opens its OS window, the others join it. A Workspace
split over two OS windows thus gets its tabs back in both.

The Sidebar is docked in the OS window of the group that held it (the first
OS window when no tab came back to that group), and the Workspace that was
active is switched to last. A Workspace whose snapshot file is missing is
skipped; so is switching to an active Workspace that did not open. OS window
size and monitor are not recorded, so kitty places the new OS windows itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from kitty_workspaces.snapshot_index import SnapshotIndex


@dataclass(frozen=True, slots=True)
class OpenSnapshot:
    """Open the Workspace `name` from its snapshot, in the first OS window."""

    name: str


@dataclass(frozen=True, slots=True)
class MoveTab:
    """Move tab `tab` (index among the opened Workspace's tabs) of `workspace` to the OS window of group `os_window`."""

    workspace: str
    tab: int
    os_window: int


@dataclass(frozen=True, slots=True)
class DockSidebar:
    """Dock the Sidebar in the OS window of group `os_window`."""

    os_window: int


@dataclass(frozen=True, slots=True)
class SwitchTo:
    """Make the open Workspace `name` the active one."""

    name: str


RestoreStep = OpenSnapshot | MoveTab | DockSidebar | SwitchTo

SnapshotTabs = Callable[[str], tuple[int, ...] | None]
"""The OS window group of each tab of a Workspace's snapshot; None when the snapshot file is missing."""


def plan_restore(index: SnapshotIndex, snapshot_tabs: SnapshotTabs) -> tuple[RestoreStep, ...]:
    """The steps resuming `index`; `snapshot_tabs(name)` reads the Workspace's snapshot file."""
    tabs = {name: groups for name in index.workspaces if (groups := snapshot_tabs(name)) is not None}
    steps: list[RestoreStep] = [OpenSnapshot(name) for name in tabs]
    opened_groups = {0}
    for group, os_window in enumerate(index.os_windows[1:], start=1):
        for name in os_window.workspaces:
            moves = [
                MoveTab(name, tab, group) for tab, tab_group in enumerate(tabs.get(name, ())) if tab_group == group
            ]
            steps.extend(moves)
            if moves:
                opened_groups.add(group)
    sidebar = next((group for group, os_window in enumerate(index.os_windows) if os_window.has_sidebar), None)
    if sidebar is not None:
        steps.append(DockSidebar(sidebar if sidebar in opened_groups else 0))
    if index.active is not None and index.active in tabs:
        steps.append(SwitchTo(index.active))
    return tuple(steps)

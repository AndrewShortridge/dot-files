"""Kitty read: what one snapshot pass reads of kitty, cheap to take on every pass. Pure, no I/O.

A pass first reads every tab's shape (its Workspace, title, layout, window
groups and focus), which costs a few attribute reads per tab. Comparing that
shape with the last pass's tells which Workspaces changed; only their tabs
are then captured in full (`TabRead.capture`: layout state, each window's
directory and command line), which costs more. Both kitty readers (the kitty
object reader and its `ls` fallback) give this one model.

The Sidebar's row step reads each tab's shape the same way, then where its
active window is (`TabRead.active_window`) to find the Workspace repo; that
too is read only when asked.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TypeVar

from kitty_workspaces.resumable_programs import command_argv
from kitty_workspaces.snapshot_writer import TabCapture

_Window = TypeVar("_Window")


@dataclass(frozen=True, slots=True)
class WindowReports:
    """What windows reported through shell integration, by window id."""

    cwds: Mapping[int, str]
    """The directory each window last reported."""
    commands: Mapping[int, str]
    """The command line each window's shell is running."""

    def cmdline(self, window_id: int, foreground: Callable[[], tuple[str, ...] | None]) -> tuple[str, ...] | None:
        """The command line the window runs; None for a shell waiting at its prompt.

        A reported command counts when it is one plain command. A window that
        reported a directory but no command is at its prompt. Only a window that
        never reported is read from the system, through `foreground`.
        """
        command = self.commands.get(window_id)
        if command is not None:
            return command_argv(command)
        return None if window_id in self.cwds else foreground()


Capture = Callable[[WindowReports], TabCapture]
"""Captures the tab in full, given what its windows reported through shell integration."""


@dataclass(frozen=True, slots=True)
class WindowPlace:
    """Where a window is, as the row step finds a Workspace repo: read only when asked."""

    window_id: int
    last_focused_at: float
    """When the window, or any window of its group, last had focus (kitty's monotonic clock); 0 for never."""
    system_directory: Callable[[], str]
    """The directory read from the system: its foreground process's, else its first process's; '' when unknown."""
    is_remote: Callable[[], bool]
    """Whether it runs ssh to another host: kitty's rule (`Window.child_is_remote`, see `runs_ssh`) over its foreground
    process group, as far as the reader can find that group's processes (kitty_objects: those below the shell that
    started the job)."""
    foreground_group: Callable[[], int | None]
    """Its foreground process group, which `is_remote` reads; None when unknown, and when `is_remote` costs nothing."""


@dataclass(frozen=True, slots=True)
class WindowTab:
    """The tab a window is in, as kitty shows it."""

    workspace: str | None
    """The Workspace of the tab; None when the window is in none (a plain tab, an OS-window dock)."""
    title: str
    """The tab's title as kitty shows it: the one the user gave it, else its active window's; '' for no tab."""
    tab_id: int
    """The tab's id; 0 for no tab."""


def runs_ssh(argv: Sequence[str]) -> bool:
    """Whether a process with command line `argv` is ssh: kitty's remote rule, plus kitty's own `kitten ssh`."""
    if not argv:
        return False
    program = os.path.basename(argv[0]).lower()
    return program == "ssh" or (program == "kitten" and list(argv[1:2]) == ["ssh"])


def active_first(groups: Sequence[Sequence[_Window]], active_group: int) -> list[Sequence[_Window]]:
    """A tab's window groups with its active group (`active_group`, -1 for none) visited first, then all in order."""
    return [*groups[active_group : active_group + 1], *groups] if active_group >= 0 else list(groups)


def focused_last(
    groups: Sequence[Sequence[_Window]], active_group: int, focused_at: Callable[[_Window], float]
) -> tuple[_Window, float] | None:
    """The base window of the group focused last, the active group on a tie, with when; None when every group is empty.

    Both kitty readers find a tab's active window by this rule, so an overlay never stands for its group.
    """
    found: tuple[_Window, float] | None = None
    for group in active_first(groups, active_group):
        if not group:
            continue
        at = max(map(focused_at, group))
        if found is None or at > found[1]:
            found = (group[0], at)
    return found


def _no_place() -> WindowPlace | None:
    return None


def _no_windows() -> tuple[int, ...]:
    return ()


@dataclass(frozen=True, slots=True)
class TabRead:
    """A tab's shape: when it is unchanged, so is the tab's snapshot, but for split sizes and windows' directories."""

    tab_id: int
    workspace: str | None
    """The Workspace the tab belongs to; None when it belongs to none."""
    title: str | None
    """Only a title the user set."""
    layout: str
    groups: tuple[tuple[int, ...], ...]
    """The window ids of each window group in layout order, docks left out."""
    active_group: int
    """Index into `groups` of the active group; -1 when there is none."""
    is_active: bool
    """The tab is the active tab of its OS window."""
    capture: Capture = field(compare=False, repr=False)
    window_tab_ids: tuple[str, ...] = ()
    """The Lasting tab id each window of `groups` carries, flattened in the same order; '' for none."""
    active_window: Callable[[], WindowPlace | None] = field(default=_no_place, compare=False, repr=False)
    """The window of its group focused last, the active group on a tie; None when it has none. Read only when called."""
    tab_windows: Callable[[], tuple[int, ...]] = field(default=_no_windows, compare=False, repr=False)
    """The ids of every window of the tab, its tab docks and window docks included, the OS-window docks left out
    (kitty's `WindowList.iter_tab_windows`: they belong to no one tab). Read only when called."""

    @property
    def lasting_tab_id(self) -> str | None:
        """The Lasting tab id its first window carries; after a pass assigned ids, every window of a Workspace tab."""
        return (self.window_tab_ids[0] or None) if self.window_tab_ids else None


@dataclass(frozen=True, slots=True)
class KittyRead:
    os_windows: tuple[tuple[TabRead, ...], ...]
    """Every OS window's tabs in tab-bar order."""
    active_os_window: int
    """Index into `os_windows` of the OS window kitty acts on; -1 when there is none."""
    sidebar_os_window: int = -1
    """Index into `os_windows` of the OS window whose OS-window docks hold the Sidebar; -1 when kitty has none."""

    def tabs(self) -> Iterator[TabRead]:
        return (tab for os_window in self.os_windows for tab in os_window)

    def workspaces(self) -> dict[str, tuple[TabRead, ...]]:
        """Each open Workspace's tabs, the Workspaces in Workspace order (the order of their first tabs)."""
        found: dict[str, list[TabRead]] = {}
        for tab in self.tabs():
            if tab.workspace is not None:
                found.setdefault(tab.workspace, []).append(tab)
        return {name: tuple(tabs) for name, tabs in found.items()}

    def active_workspace(self) -> str | None:
        """The Workspace of the active tab of the OS window kitty acts on."""
        if not 0 <= self.active_os_window < len(self.os_windows):
            return None
        return next((tab.workspace for tab in self.os_windows[self.active_os_window] if tab.is_active), None)

    def window_workspaces(self) -> dict[int, str | None]:
        """Every window's Workspace, by window id."""
        return {window_id: tab.workspace for tab in self.tabs() for group in tab.groups for window_id in group}

    def has_tabs(self) -> bool:
        """Whether kitty still has a tab: false once its last OS window is closing, as kitty ends."""
        return any(self.os_windows)

    def os_window_groups(self) -> tuple[int, ...]:
        """The OS windows a restore brings back, as indexes into `os_windows`: those with a Workspace's tab or the Sidebar."""
        return tuple(
            index
            for index, tabs in enumerate(self.os_windows)
            if index == self.sidebar_os_window or any(tab.workspace is not None for tab in tabs)
        )

    def tab_groups(self) -> dict[str, tuple[int, ...]]:
        """For each open Workspace, in Workspace order, the OS window group (index into `os_window_groups()`) of each of its tabs."""
        found: dict[str, list[int]] = {}
        for group, index in enumerate(self.os_window_groups()):
            for tab in self.os_windows[index]:
                if tab.workspace is not None:
                    found.setdefault(tab.workspace, []).append(group)
        return {name: tuple(groups) for name, groups in found.items()}

    def sidebar_tabs(self) -> tuple[TabRead, ...] | None:
        """The tabs of the Sidebar's OS window; None when kitty has no Sidebar."""
        if not 0 <= self.sidebar_os_window < len(self.os_windows):
            return None
        return self.os_windows[self.sidebar_os_window]

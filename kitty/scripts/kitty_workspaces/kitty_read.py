"""Kitty read: what one snapshot pass reads of kitty, cheap to take on every pass. Pure, no I/O.

A pass first reads every tab's shape (its Workspace, title, layout, window
groups and focus), which costs a few attribute reads per tab. Comparing that
shape with the last pass's tells which Workspaces changed; only their tabs
are then captured in full (`TabRead.capture`: layout state, each window's
directory and command line), which costs more. Both kitty readers (the kitty
object reader and its `ls` fallback) give this one model.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field

from kitty_workspaces.resumable_programs import command_argv
from kitty_workspaces.snapshot_writer import TabCapture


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

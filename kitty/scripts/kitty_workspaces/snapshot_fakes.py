"""Test doubles for Workspace snapshots: kitty's tab and window objects, a Boss over them, and a main loop with a clock.

The fake Boss answers an in-process `ls` from the same objects, as kitty
does, so the kitty object reader and its `ls` fallback can be compared on one
kitty. Lives in the package next to fakes.py for the same reason.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from kitty_workspaces.fakes import FakeClock
from kitty_workspaces.kitty_objects import SESSION_SKIP_VAR
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR


@dataclass
class FakeChild:
    """A window's child process: the test process itself, so its directory is the test's."""

    child_fd: int | None = None
    pid: int | None = field(default_factory=os.getpid)


@dataclass
class FakeKittyWindow:
    id: int
    created_in_session_name: str = ""
    user_vars: dict[str, str] = field(default_factory=dict[str, str])
    last_focused_at: float = 0.0
    child: FakeChild = field(default_factory=FakeChild)


@dataclass
class FakeGroup:
    id: int
    windows: list[FakeKittyWindow]


@dataclass
class FakeWindowList:
    groups: list[FakeGroup]
    active_main_group: FakeGroup | None


@dataclass
class FakeLayout:
    name: str


@dataclass
class FakeKittyTab:
    id: int
    name: str
    current_layout: FakeLayout
    enabled_layouts: list[str]
    windows: FakeWindowList
    layout_state: dict[str, object]

    def serialize_layout_state_for_session(self) -> dict[str, object]:
        return self.layout_state


@dataclass
class FakeTabManager:
    tabs: list[FakeKittyTab]
    active_tab: FakeKittyTab | None
    os_window_docks: list[FakeGroup] = field(default_factory=list[FakeGroup])
    """The groups docked to the OS window; `ls` lists them with its active tab, marked `dock`."""


@dataclass
class FakeKittyBoss:
    """kitty's Boss as the snapshot pass reads it: its OS windows' tab managers and an in-process `ls`."""

    os_window_map: dict[int, FakeTabManager]
    active_tab_manager: FakeTabManager | None = None
    actions: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        if args == ("ls",):
            return json.dumps(self.ls_tree())
        self.actions.append(args)
        match args:
            case ("set-user-vars", match, assignment) if match.startswith("--match="):
                self._set_user_var(match.removeprefix("--match="), assignment)
            case _:
                pass
        return None

    def _set_user_var(self, match: str, assignment: str) -> None:
        """`set-user-vars --match=id:N or id:M NAME=VALUE`, the one form the snapshot pass sends."""
        window_ids = {int(term.removeprefix("id:")) for term in match.split(" or ")}
        name, _, value = assignment.partition("=")
        for tab_manager in self.os_window_map.values():
            for tab in tab_manager.tabs:
                for group in tab.windows.groups:
                    for window in group.windows:
                        if window.id in window_ids:
                            window.user_vars[name] = value

    def ls_tree(self) -> list[dict[str, object]]:
        """`ls` of these objects, as kitty 0.51.1 sends it (the fields the readers use)."""
        return [
            {
                "id": os_window_id,
                "is_focused": tab_manager is self.active_tab_manager,
                "last_focused": tab_manager is self.active_tab_manager,
                "tabs": [
                    _ls_tab(tab, tab is tab_manager.active_tab, tab_manager.os_window_docks) for tab in tab_manager.tabs
                ],
            }
            for os_window_id, tab_manager in self.os_window_map.items()
        ]


def kitty_tab(
    tab_id: int, workspace: str, *window_ids: int, title: str = "", layout: str = "tall", active: int = 0
) -> FakeKittyTab:
    """A tab of `window_ids`, each its own group, created in the Workspace `workspace` ('' for none)."""
    groups = [FakeGroup(window_id, [FakeKittyWindow(window_id, workspace)]) for window_id in window_ids]
    state: dict[str, object] = {"class": layout.title(), "all_windows": {"window_groups": list(window_ids)}}
    return FakeKittyTab(
        id=tab_id,
        name=title,
        current_layout=FakeLayout(layout),
        enabled_layouts=["tall", "stack"],
        windows=FakeWindowList(groups, groups[active] if groups else None),
        layout_state=state,
    )


def kitty_boss(*os_windows: list[FakeKittyTab]) -> FakeKittyBoss:
    """kitty with one OS window per entry, each acting on its first tab; kitty acts on the first OS window."""
    tab_managers = [FakeTabManager(tabs, tabs[0] if tabs else None) for tabs in os_windows]
    return FakeKittyBoss(
        dict(enumerate(tab_managers, start=1)), active_tab_manager=tab_managers[0] if tab_managers else None
    )


def dock_sidebar(tab_manager: FakeTabManager, window_id: int) -> None:
    """Dock the Sidebar to the OS window of `tab_manager` as window `window_id`, as sidebar_dock does."""
    sidebar = FakeKittyWindow(window_id, user_vars={SIDEBAR_VAR: "1", SESSION_SKIP_VAR: "1"})
    tab_manager.os_window_docks.append(FakeGroup(window_id, [sidebar]))


@dataclass
class FakeMainLoop:
    """kitty's main loop: one-shot timers that fire when the test moves the clock past them."""

    clock: FakeClock = field(default_factory=FakeClock)
    timers: list[tuple[float, Callable[[], None]]] = field(default_factory=list[tuple[float, Callable[[], None]]])

    def arm(self, delay_s: float, fire: Callable[[], None]) -> None:
        self.timers.append((self.clock.now + delay_s, fire))

    def advance(self, seconds: float) -> None:
        """Move the clock on by `seconds`, firing each timer that falls due at its time, in order."""
        end = self.clock.now + seconds
        while due := [timer for timer in self.timers if timer[0] <= end]:
            timer = min(due, key=lambda timer: timer[0])
            self.timers.remove(timer)
            self.clock.now = timer[0]
            timer[1]()
        self.clock.now = end


def _ls_tab(tab: FakeKittyTab, is_active: bool, os_window_docks: list[FakeGroup]) -> dict[str, object]:
    active = tab.windows.active_main_group
    docks = os_window_docks if is_active else []
    return {
        "id": tab.id,
        "is_focused": is_active,
        "is_active": is_active,
        "title": tab.name or "sh",
        "title_overridden": bool(tab.name),
        "layout": tab.current_layout.name,
        "layout_state": tab.layout_state,
        "enabled_layouts": tab.enabled_layouts,
        "windows": [
            {
                "id": window.id,
                "pid": window.child.pid,
                "is_focused": False,
                "is_active": group is active,
                "session_name": window.created_in_session_name,
                "user_vars": window.user_vars,
                "cwd": os.getcwd(),
                "last_focused_at": window.last_focused_at,
                "foreground_processes": _foreground_processes(window.child.pid),
            }
            for group in [*tab.windows.groups, *docks]
            for window in group.windows
        ],
        "groups": [{"id": group.id, "windows": [window.id for window in group.windows]} for group in tab.windows.groups]
        + [
            {"id": dock.id, "windows": [window.id for window in dock.windows], "dock": {"edge": "left"}}
            for dock in docks
        ],
    }


def _foreground_processes(pid: int | None) -> list[dict[str, object]]:
    """The window's foreground process as kitty's `ls` reports it: its child process, read from /proc like kitty."""
    try:
        raw = b"" if pid is None else Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        raw = b""
    cmdline = [os.fsdecode(arg) for arg in raw.split(b"\0")[:-1]]
    return [{"pid": pid, "cmdline": cmdline, "cwd": os.getcwd()}] if cmdline else []

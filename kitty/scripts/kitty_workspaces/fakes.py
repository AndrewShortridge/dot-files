"""Test doubles: a Workspaces port fake, snapshot builders, a clock, a kitty pid and fake kitty objects for dock_focus.

Lives in the package so every Workspaces test imports them by one name;
scripts/tests has no package name of its own (see kitty_remote.fake_kitty).
`ls` tree builders live in kitty_remote.fake_tree.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from kitty_remote.fake_tree import window
from kitty_remote.tree import Window

from kitty_workspaces.dock_focus import DockSpec, KittyWindow
from kitty_workspaces.domain import OSWindowSnapshot, TabSnapshot
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR


@dataclass
class FakeClock:
    """A monotonic clock that moves only when the test sets `now`."""

    now: float = 0.0

    def __call__(self) -> float:
        return self.now


def unused_kitty_pid() -> int:
    """A kitty pid no Sidebar listens for: this test process's own pid shifted past the pid range."""
    return os.getpid() + (1 << 22)


def sidebar_window(window_id: int) -> Window:
    """The Sidebar dock's window as `ls` reports it."""
    return window(window_id, user_vars={SIDEBAR_VAR: "1"})


def snapshot(
    *workspaces: str | None, active: str | None = None, sidebar: int | None = None, sidebar_focused: bool = False
) -> OSWindowSnapshot:
    """An OS window with one tab per entry of `workspaces` (None: a tab of no Workspace)."""
    return OSWindowSnapshot(
        tabs=tuple(TabSnapshot(name) for name in workspaces),
        active_workspace=active,
        sidebar_window_id=sidebar,
        sidebar_focused=sidebar_focused,
    )


@dataclass
class FakeWorkspaces:
    """A Workspaces port over fixed OS windows; records what is asked of kitty in `calls`.

    `os_windows` maps a window id to the OS window holding it, and None to the
    one kitty acts on. Docking puts a Sidebar with id `docked_id` into the
    latter; closing a Sidebar takes it out of every OS window.
    """

    os_windows: dict[int | None, OSWindowSnapshot]
    sidebars: list[int] = field(default_factory=list[int])
    docked_id: int = 100
    calls: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        return self.os_windows.get(window_id)

    def switch_to(self, name: str) -> None:
        self.calls.append(("switch_to", name))

    def create(self, name: str, cwd: str) -> None:
        self.calls.append(("create", name, cwd))

    def save_recipe(self, name: str, recipes_dir: Path) -> None:
        self.calls.append(("save_recipe", name, recipes_dir))

    def sidebar_window_ids(self) -> tuple[int, ...]:
        return tuple(self.sidebars)

    def dock_sidebar(self) -> None:
        self.calls.append(("dock_sidebar",))
        self.sidebars.append(self.docked_id)
        self.os_windows[None] = replace(self.os_windows[None], sidebar_window_id=self.docked_id)

    def close_window(self, window_id: int) -> None:
        self.calls.append(("close_window", window_id))
        self.sidebars.remove(window_id)
        for key, os_window in self.os_windows.items():
            if os_window.sidebar_window_id == window_id:
                self.os_windows[key] = replace(os_window, sidebar_window_id=None)

    def release_sidebar_focus(self) -> None:
        self.calls.append(("release_sidebar_focus",))


@dataclass
class FakeDockGroup:
    dock: DockSpec = DockSpec(edge="left", size=24, size_is_percent=False, focusable=False)


@dataclass
class FakeWindowList:
    docks: dict[int, FakeDockGroup]
    previous_group_activations: int = 0

    def dock_for_window_id(self, window_id: int) -> FakeDockGroup | None:
        return self.docks.get(window_id)

    def make_previous_group_active(self) -> None:
        self.previous_group_activations += 1


@dataclass
class FakeTab:
    windows: FakeWindowList


@dataclass
class FakeWindow:
    tab: FakeTab

    @property
    def tabref(self) -> Callable[[], FakeTab | None]:
        return lambda: self.tab


@dataclass
class FakeBoss:
    """kitty's Boss as dock_focus sees it; `active_window` follows set_active_window."""

    window_id_map: dict[int, FakeWindow]
    active_window: object = None
    switched_os_window: list[bool] = field(default_factory=list[bool])

    def set_active_window(self, window: KittyWindow, switch_os_window_if_needed: bool = False) -> object:
        self.active_window = window
        self.switched_os_window.append(switch_os_window_if_needed)
        return None


ACTIVE_WINDOW_ID = 1


def boss_with_dock(dock_id: int) -> FakeBoss:
    """kitty with one tab holding the active window ACTIVE_WINDOW_ID and the dock window `dock_id`."""
    tab = FakeTab(FakeWindowList(docks={dock_id: FakeDockGroup()}))
    boss = FakeBoss(window_id_map={ACTIVE_WINDOW_ID: FakeWindow(tab), dock_id: FakeWindow(tab)})
    boss.active_window = boss.window_id_map[ACTIVE_WINDOW_ID]
    return boss


def dock_group(boss: FakeBoss, dock_id: int) -> FakeDockGroup:
    """The window group of the dock window `dock_id`, as kitty's tab holds it."""
    return boss.window_id_map[dock_id].tab.windows.docks[dock_id]

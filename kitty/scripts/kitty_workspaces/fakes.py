"""Test doubles: Workspaces and Recipes port fakes, a prompt, snapshot builders, a clock, a kitty pid, kitty objects.

Lives in the package so every Workspaces test imports them by one name;
scripts/tests has no package name of its own (see kitty_remote.fake_kitty).
`ls` tree builders live in kitty_remote.fake_tree.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from kitty_remote.fake_tree import window
from kitty_remote.tree import Window
from kitty_workspaces_recency import RecencyEntry

from kitty_workspaces.adapter import recipe_path
from kitty_workspaces.dock_focus import DockSpec, KittyWindow
from kitty_workspaces.domain import OpenWorkspaces, OSWindowSnapshot, TabSnapshot
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR
from kitty_workspaces.resumable_programs import NO_RESUMABLE_PROGRAMS, ResumableRules
from kitty_workspaces.save import CapturedWorkspace
from kitty_workspaces.snapshot_writer import TabCapture
from kitty_workspaces.tab_move_planner import BarTab, TabBarState, TabMove, kitty_move
from kitty_workspaces.workspace_order import Direction


@dataclass
class FakeClock:
    """A monotonic clock that moves only when the test sets `now`."""

    now: float = 0.0

    def __call__(self) -> float:
        return self.now


def unused_kitty_pid() -> int:
    """A kitty pid no Sidebar listens for: this test process's own pid shifted past the pid range."""
    return os.getpid() + (1 << 22)


def sidebar_window(window_id: int, *, program_status: Sequence[Mapping[str, object]] | None = None) -> Window:
    """The Sidebar dock's window as `ls` reports it; with `program_status`, it lists those records."""
    return window(window_id, user_vars={SIDEBAR_VAR: "1"}, program_status=program_status)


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
class FakePrompt:
    """A user giving `answers` in turn (None: cancelling); records the conversation."""

    answers: Iterable[str | None]
    said: list[str] = field(default_factory=list[str])

    def __post_init__(self) -> None:
        self._answers = iter(self.answers)

    def ask(self, question: str) -> str | None:
        self.said.append(question)
        return next(self._answers)

    def tell(self, message: str) -> None:
        self.said.append(message)


@dataclass
class FakeWorkspaces:
    """A Workspaces port over fixed OS windows; records what is asked of kitty in `calls`.

    `os_windows` maps a window id to the OS window holding it, and None to the
    one kitty acts on. Docking puts a Sidebar with id `docked_id` into the
    latter; closing a Sidebar takes it out of every OS window. `recipes` holds
    the Workspace recipe files there are; saving a recipe adds one. `recent`
    is the Workspace recency; the open Workspaces are those of `os_windows`.
    `open_lasting_tab_ids` are the Lasting tab ids open tabs carry, and
    `indexed_lasting_tab_ids` those of the snapshot index in each snapshots dir.
    """

    os_windows: dict[int | None, OSWindowSnapshot]
    sidebars: list[int] = field(default_factory=list[int])
    docked_id: int = 100
    calls: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])
    recipes: set[Path] = field(default_factory=set[Path])
    recent: dict[str, RecencyEntry] = field(default_factory=dict[str, RecencyEntry])
    open_lasting_tab_ids: frozenset[str] = frozenset()
    indexed_lasting_tab_ids: dict[Path, frozenset[str]] = field(default_factory=dict[Path, frozenset[str]])

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        return self.os_windows.get(window_id)

    def open_workspaces(self) -> OpenWorkspaces:
        acting = self.os_windows.get(None)
        return OpenWorkspaces(
            names=frozenset(
                tab.workspace for os_window in self.os_windows.values() for tab in os_window.tabs if tab.workspace
            ),
            active=None if acting is None else acting.active_workspace,
        )

    def recency(self) -> Mapping[str, RecencyEntry]:
        return self.recent

    def lasting_tab_ids_to_keep(self, snapshots_dir: Path) -> frozenset[str]:
        return self.open_lasting_tab_ids | self.indexed_lasting_tab_ids.get(snapshots_dir, frozenset())

    def switch_to(self, name: str) -> None:
        self.calls.append(("switch_to", name))

    def create(self, name: str, cwd: str) -> None:
        self.calls.append(("create", name, cwd))

    def save_recipe(self, name: str, recipes_dir: Path) -> None:
        self.calls.append(("save_recipe", name, recipes_dir))
        self.recipes.add(recipe_path(recipes_dir, name))

    def has_recipe(self, name: str, recipes_dir: Path) -> bool:
        return recipe_path(recipes_dir, name) in self.recipes

    def close(self, name: str | None) -> None:
        self.calls.append(("close", name))

    def ask_to_close(self, name: str, recipes_dir: Path) -> None:
        self.calls.append(("ask_to_close", name, recipes_dir))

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
class FakeRecipes:
    """The save use case's Recipes port over the fixed captures of the open Workspaces, `active` the active one.

    Recipes written land in `written` (recipe path to text); `changes` counts the Sidebar being told.
    """

    open_workspaces: dict[str, tuple[TabCapture, ...]]
    active: str | None = None
    home: Path = Path("/config/workspaces")
    resumable: ResumableRules = NO_RESUMABLE_PROGRAMS
    written: dict[Path, str] = field(default_factory=dict[Path, str])
    changes: int = 0

    def directory(self) -> Path:
        return self.home

    def capture(self, name: str | None) -> CapturedWorkspace | None:
        target = self.active if name is None else name
        tabs = None if target is None else self.open_workspaces.get(target)
        return None if target is None or tabs is None else CapturedWorkspace(target, tabs)

    def rules(self) -> ResumableRules:
        return self.resumable

    def write(self, directory: Path, name: str, text: str) -> None:
        self.written[recipe_path(directory, name)] = text

    def changed(self) -> None:
        self.changes += 1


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


@dataclass
class FakeTabBar:
    """A TabBar port over tabs in `order`, showing what kitty.conf's `tab_bar_filter` shows; records `calls`.

    `workspaces` gives each tab's Workspace (None: none). Shown are the active tab, the tabs of no
    Workspace, and those of the active tab's Workspace and of `last_switched`, the Workspace kitty
    switched to last (`session:~ or session:^$`). Moves are kitty's own (tab_move_planner.kitty_move).
    """

    workspaces: dict[int, str | None]
    order: list[int]
    active: int
    last_switched: str | None
    calls: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])

    def state(self) -> TabBarState:
        shown = (None, self.workspaces[self.active], self.last_switched)
        return TabBarState(
            tabs=tuple(
                BarTab(tab_id, self.workspaces[tab_id], tab_id == self.active or self.workspaces[tab_id] in shown)
                for tab_id in self.order
            ),
            active=self.active,
        )

    def focus_tab(self, tab_id: int) -> None:
        self.calls.append(("focus_tab", tab_id))
        self.active = tab_id

    def move_active_tab(self, direction: Direction) -> None:
        self.calls.append(("move_active_tab", direction))
        self.order = [tab.tab_id for tab in kitty_move(self.state().tabs, TabMove(self.active, direction))]

"""Live-test support for the Workspace live tests: private kitty instances set up for Workspaces.

Each instance is a private kitty (kitty_remote.live_testing) whose kitty.conf
carries this repo's `tab_bar_filter` and Workspace watcher, with the test's
Workspace recipes in its recipes dir, so `goto_session` resolves into it.
"""

from __future__ import annotations

import os
from collections.abc import Generator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import (
    QUIET_S,
    REPO,
    KittyInstance,
    LiveKittyTestCase,
    binary,
    real_conf_line,
    settled,
    skip_unless_live,
    wait_until,
)
from kitty_remote.tree import OSWindow, Tab, dock_window_ids, focused_os_window
from kitty_workspaces.adapter import RECIPE_SUFFIX, RECIPES_DIR, KittyWorkspaces
from kitty_workspaces.kitten_command import kitten_action
from kitty_workspaces.kitty_snapshot import sidebar_window_ids

skip_unless_live_workspaces: Final = skip_unless_live("WORKSPACES_LIVE")

WATCHER: Final = REPO / "scripts" / "kitty_workspaces_watcher.py"
AUTOSTART_WATCHER: Final = REPO / "scripts" / "kitty_sidebar_autostart.py"

ALPHA: Final = "alpha"
BETA: Final = "beta proj"
GAMMA: Final = "gamma"


@dataclass(frozen=True, slots=True)
class WorkspaceKitty(KittyInstance):
    """A private kitty with this repo's Workspace watcher: the Workspaces port and recipes on top of remote control."""

    @property
    def workspaces(self) -> KittyWorkspaces:
        """The Workspaces port on this instance, as the Workspace code uses it."""
        return KittyWorkspaces(self)

    def kitten(self, *subcommand: str) -> None:
        """Run the Workspace kitten as a key binding would (kitten_command)."""
        self.action(*kitten_action(*subcommand))

    @property
    def recipes_dir(self) -> Path:
        """Where this kitty keeps its Workspace recipes."""
        return self.config_dir / RECIPES_DIR

    def add_recipe(self, name: str, tab_count: int) -> None:
        """A Workspace recipe `name` in the recipes dir: `tab_count` tabs of one shell each."""
        tabs = (f"new_tab {name} {n}\ncd {self.config_dir}\nlaunch\n" for n in range(1, tab_count + 1))
        self.recipes_dir.mkdir(exist_ok=True)
        (self.recipes_dir / f"{name}{RECIPE_SUFFIX}").write_text("".join(tabs))


def private_kitty(
    *, autostart_sidebar: bool = False, extra_watchers: Sequence[Path] = ()
) -> AbstractContextManager[WorkspaceKitty]:
    """A running private kitty with one plain tab and the Workspace watcher; ended and removed on exit, whatever happens.

    `autostart_sidebar` adds the Sidebar auto-start watcher to its kitty.conf, as the user's has;
    `extra_watchers` come after this repo's watchers.
    """
    watchers = ((WATCHER, AUTOSTART_WATCHER) if autostart_sidebar else (WATCHER,)) + tuple(extra_watchers)
    conf = (real_conf_line("tab_bar_filter"), *(f"watcher {watcher}" for watcher in watchers))
    return WorkspaceKitty.private(conf, prefix="ws-live-")


@contextmanager
def private_drawer(host: WorkspaceKitty) -> Generator[WorkspaceKitty]:
    """A Drawer (`kitten quick-access-terminal`) drawn with `host`'s kitty.conf; ended on exit, whatever happens."""
    name = f"ws-live-drawer-{os.getpid()}"
    address = f"unix:@{name}"
    argv = [
        binary("kitten"),
        "quick-access-terminal",
        "--override",
        f"kitty_conf={host.config_dir / 'kitty.conf'}",
        "--instance-group",
        name,
        "--listen-on",
        address,
    ]
    with WorkspaceKitty.running(argv, address, host.config_dir, "drawer.log") as drawer:
        yield drawer


def active_tab(os_window: OSWindow) -> Tab:
    return next(tab for tab in os_window["tabs"] if tab["is_active"])


def tab_sessions(tab: Tab) -> set[str]:
    """The `session_name`s of the tab's windows, docks left out."""
    docks = dock_window_ids(tab)
    return {window["session_name"] for window in tab["windows"] if window["id"] not in docks}


def sidebar_placements(tree: Sequence[OSWindow]) -> list[tuple[int, int]]:
    """(OS window id, Sidebar window id) for every Sidebar, by the OS window it is docked in."""
    sidebars = set(sidebar_window_ids(tree))
    return [
        (os_window["id"], window_id)
        for os_window in tree
        for tab in os_window["tabs"]
        for window_id in dock_window_ids(tab) & sidebars
    ]


@skip_unless_live_workspaces
class LiveWorkspaceTestCase(LiveKittyTestCase):
    """A private kitty holding one plain tab, with the recipes alpha (2 tabs), `beta proj` (2 tabs) and gamma (1 tab)."""

    kitty: WorkspaceKitty

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty())
        self.kitty.add_recipe(ALPHA, 2)
        self.kitty.add_recipe(BETA, 2)
        self.kitty.add_recipe(GAMMA, 1)

    def open(self, *names: str) -> None:
        for name in names:
            self.kitty.workspaces.switch_to(name)

    def os_window(self) -> OSWindow:
        """The OS window kitty acts on."""
        os_window = focused_os_window(self.kitty.ls())
        assert os_window is not None, "kitty has no OS window"
        return os_window

    def open_os_window(self) -> int:
        """Open a second OS window and wait until kitty acts on it; its id."""
        first = self.os_window()["id"]
        self.kitty.action("new_os_window")
        self.assertTrue(wait_until(lambda: self.os_window()["id"] != first), "kitty never acted on the new OS window")
        return self.os_window()["id"]

    def active_tab(self) -> Tab:
        return active_tab(self.os_window())

    def active_sessions(self) -> set[str]:
        return tab_sessions(self.active_tab())

    def active_workspace(self) -> str | None:
        """The active Workspace as the Workspace code reads it."""
        snapshot = self.kitty.workspaces.os_window(None)
        assert snapshot is not None, "kitty has no OS window"
        return snapshot.active_workspace

    def tabs_of(self, session: str) -> list[int]:
        return [tab["id"] for tab in self.os_window()["tabs"] if tab_sessions(tab) == {session}]

    def tab_ids(self) -> list[int]:
        return [tab["id"] for tab in self.os_window()["tabs"]]

    def close_active_workspace(self) -> None:
        """`close_session .`, then wait for kitty to close the windows on its next loop tick."""
        (closing,) = self.active_sessions()
        self.kitty.action("close_session", ".")
        self.assertTrue(wait_until(lambda: not self.tabs_of(closing)), f"{closing} stayed open")

    def sidebar_docked_in(self, os_window_id: int) -> int:
        """The id of the one Sidebar, once it is docked in OS window `os_window_id` and stays there alone."""

        def placements() -> list[tuple[int, int]]:
            return sidebar_placements(self.kitty.ls())

        arrived = wait_until(lambda: [os_window for os_window, _ in placements()] == [os_window_id])
        self.assertTrue(arrived, f"Sidebars (OS window, window): {placements()}, none alone in {os_window_id}")
        ((os_window, sidebar),) = settled(placements, QUIET_S)
        self.assertEqual(os_window, os_window_id, "the Sidebar did not stay")
        return sidebar

    def assertSidebarGone(self) -> None:
        self.assertTrue(wait_until(lambda: not self.kitty.workspaces.sidebar_window_ids()), "the Sidebar stayed")

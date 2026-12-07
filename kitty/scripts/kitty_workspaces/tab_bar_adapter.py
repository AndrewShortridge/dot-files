"""Tab bar adapter: the tab-move use case's TabBar port over kitty's own remote-control commands, run in its process.

It reads the OS window kitty acts on from `ls`, each tab's Workspace as the
snapshot reader does (kitty_snapshot), and the tabs the tab bar shows from
`ls --match-tab` with this repo's `tab_bar_filter` (TAB_BAR_FILTER, which a
test keeps equal to kitty.conf's). It focuses a tab with `focus-tab` and
moves the active one with kitty's `move_tab_forward`/`move_tab_backward`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, cast

from kitty_remote.client import action_string
from kitty_remote.tree import OSWindow, focused_os_window, parse_tree

from kitty_workspaces.kitty_snapshot import os_window_snapshot
from kitty_workspaces.tab_move_planner import BarTab, TabBarState
from kitty_workspaces.transports import RemoteControlBoss
from kitty_workspaces.workspace_order import Direction

TAB_BAR_FILTER: Final = "session:~ or session:^$"
"""kitty.conf's `tab_bar_filter`: the active Workspace's tabs and those of no Workspace."""
SHOWN_TABS: Final = f"state:active or ({TAB_BAR_FILTER})"
"""The tabs a tab bar shows: kitty always shows each OS window's active tab, whatever the filter says."""


@dataclass(frozen=True, slots=True)
class KittyTabBar:
    boss: RemoteControlBoss

    def state(self) -> TabBarState | None:
        tree = self._ls()
        os_window = focused_os_window(tree)
        snapshot = os_window_snapshot(tree, window_id=None)
        if os_window is None or snapshot is None:
            return None
        shown = {tab["id"] for shown_window in self._ls(f"--match-tab={SHOWN_TABS}") for tab in shown_window["tabs"]}
        tabs = os_window["tabs"]
        return TabBarState(
            tabs=tuple(
                BarTab(tab["id"], workspace_tab.workspace, tab["id"] in shown)
                for tab, workspace_tab in zip(tabs, snapshot.tabs, strict=True)
            ),
            active=next(tab["id"] for tab in tabs if tab["is_active"]),
        )

    def focus_tab(self, tab_id: int) -> None:
        self.boss.call_remote_control(None, ("focus-tab", f"--match=id:{tab_id}"))

    def move_active_tab(self, direction: Direction) -> None:
        name = "move_tab_forward" if direction is Direction.NEXT else "move_tab_backward"
        self.boss.call_remote_control(None, ("action", action_string(name)))

    def _ls(self, *options: str) -> list[OSWindow]:
        return parse_tree(cast("str", self.boss.call_remote_control(None, ("ls", *options))))

"""Tab moves: the use case making the planned moves with kitty's own actions, and the adapter reading kitty's tab bar."""

from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path

from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow
from kitty_workspaces.fakes import FakeTabBar
from kitty_workspaces.kitten_command import KITTEN_PATH
from kitty_workspaces.tab_bar_adapter import SHOWN_TABS, TAB_BAR_FILTER, KittyTabBar
from kitty_workspaces.tab_move_planner import BarTab, TabBarState
from kitty_workspaces.tab_moves import move_active_tab
from kitty_workspaces.workspace_order import Direction

KITTY_CONF = Path(KITTEN_PATH).parent.parent / "kitty.conf"


def reproduced(*, last_switched: str) -> FakeTabBar:
    """The reproduced layout `[alpha* | beta | beta | gamma | sh]` (tab ids 1-5), on alpha."""
    return FakeTabBar({1: "alpha", 2: "beta", 3: "beta", 4: "gamma", 5: None}, [1, 2, 3, 4, 5], 1, last_switched)


class MoveActiveTabTest(unittest.TestCase):
    def test_moves_the_tab_of_no_workspace_instead_and_refocuses_the_active_tab(self) -> None:
        tab_bar = reproduced(last_switched="alpha")
        move_active_tab(tab_bar, Direction.NEXT)
        self.assertEqual(
            tab_bar.calls,
            [("focus_tab", 5), ("move_active_tab", Direction.PREVIOUS), ("focus_tab", 1)],
        )
        self.assertEqual((tab_bar.order, tab_bar.active), ([5, 1, 2, 3, 4], 1))

    def test_a_move_past_no_hidden_tab_is_one_kitty_move(self) -> None:
        tab_bar = FakeTabBar({1: None, 2: "alpha", 3: "beta"}, [1, 2, 3], 2, "alpha")
        move_active_tab(tab_bar, Direction.PREVIOUS)
        self.assertEqual(tab_bar.calls, [("move_active_tab", Direction.PREVIOUS)])
        self.assertEqual(tab_bar.order, [2, 1, 3])

    def test_a_lone_shown_tab_does_nothing(self) -> None:
        tab_bar = FakeTabBar({1: "alpha", 2: "beta"}, [1, 2], 1, "alpha")
        move_active_tab(tab_bar, Direction.NEXT)
        self.assertEqual(tab_bar.calls, [])

    def test_the_active_tab_moves_itself_when_the_tab_of_no_workspace_sees_another_bar(self) -> None:
        # Reached alpha without switching to it: gamma was switched to last, so on sh the bar is [sh | gamma].
        tab_bar = FakeTabBar({1: "alpha", 2: "beta", 3: "beta", 4: None, 5: "gamma"}, [1, 2, 3, 4, 5], 1, "gamma")
        move_active_tab(tab_bar, Direction.NEXT)
        self.assertEqual(tab_bar.calls, [("focus_tab", 4), ("focus_tab", 1), ("move_active_tab", Direction.NEXT)])
        self.assertEqual((tab_bar.order, tab_bar.active), ([2, 3, 4, 1, 5], 1))


@dataclass
class RemoteControlBoss:
    """kitty's in-process remote control: `ls` answers `tree`, `ls --match-tab` answers `shown_tree`."""

    tree: list[OSWindow]
    shown_tree: list[OSWindow]
    commands: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        assert self_window is None
        match args:
            case ("ls",):
                return json.dumps(self.tree)
            case ("ls", option) if option == f"--match-tab={SHOWN_TABS}":
                return json.dumps(self.shown_tree)
            case _:
                self.commands.append(args)
                return None


class KittyTabBarTest(unittest.TestCase):
    def test_reads_each_tabs_workspace_and_whether_the_tab_bar_shows_it(self) -> None:
        alpha, beta, sh = tab(1, window(11, "alpha"), active=True), tab(2, window(12, "beta")), tab(3, window(13))
        other = os_window(2, tab(4, window(14, "gamma"), active=True))
        boss = RemoteControlBoss(
            tree=[os_window(1, alpha, beta, sh, focused=True), other],
            shown_tree=[os_window(1, alpha, sh, focused=True), other],
        )
        expected = (BarTab(1, "alpha", True), BarTab(2, "beta", False), BarTab(3, None, True))
        self.assertEqual(KittyTabBar(boss).state(), TabBarState(expected, active=1))

    def test_no_os_window_has_no_tab_bar(self) -> None:
        self.assertIsNone(KittyTabBar(RemoteControlBoss(tree=[], shown_tree=[])).state())

    def test_focuses_and_moves_with_kittys_own_commands(self) -> None:
        boss = RemoteControlBoss(tree=[], shown_tree=[])
        tab_bar = KittyTabBar(boss)
        tab_bar.focus_tab(7)
        tab_bar.move_active_tab(Direction.NEXT)
        tab_bar.move_active_tab(Direction.PREVIOUS)
        self.assertEqual(
            boss.commands,
            [("focus-tab", "--match=id:7"), ("action", "move_tab_forward"), ("action", "move_tab_backward")],
        )

    def test_the_filter_is_kitty_confs_tab_bar_filter(self) -> None:
        lines = KITTY_CONF.read_text().splitlines()
        self.assertIn(f"tab_bar_filter {TAB_BAR_FILTER}", lines)


if __name__ == "__main__":
    unittest.main()

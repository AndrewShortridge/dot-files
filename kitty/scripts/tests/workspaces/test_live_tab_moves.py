"""Live: the Workspace kitten's tab moves on private kitties keep Workspace order and look like kitty's own moves.

The layout is the reproduced one: a one-tab Workspace alpha, `beta proj` (two
tabs) and gamma, opened in that order, with kitty's startup tab of no
Workspace moved to the far end: `[alpha | beta proj 1 | beta proj 2 | gamma | sh]`.
"""

from __future__ import annotations

import unittest
from collections.abc import Mapping
from typing import cast

from kitty_remote.live_testing import LiveKittyTestCase, wait_until
from kitty_remote.tree import OSWindow, Tab, focused_os_window, parse_tree
from kitty_workspaces.domain import workspace_rows
from kitty_workspaces.kitten_command import MOVE_TAB_BACKWARD, MOVE_TAB_FORWARD
from kitty_workspaces.tab_bar_adapter import SHOWN_TABS
from live_support import ALPHA, BETA, GAMMA, WorkspaceKitty, private_kitty, skip_unless_live_workspaces, tab_sessions

SH = "sh"
"""The startup tab, of no Workspace (its title depends on the private config dir)."""
FORWARD, BACKWARD = "forward", "backward"
KITTY_ACTIONS = {FORWARD: "move_tab_forward", BACKWARD: "move_tab_backward"}
KITTEN_SUBCOMMANDS = {FORWARD: MOVE_TAB_FORWARD, BACKWARD: MOVE_TAB_BACKWARD}


def tab_name(tab: Tab) -> str:
    """The tab's title as the recipe names it (`beta proj 2`), or SH for a tab of no Workspace."""
    if not tab_sessions(tab) - {""}:
        return SH
    return cast("str", cast("Mapping[str, object]", tab)["title"])


def acted_on(tree: list[OSWindow]) -> OSWindow:
    os_window = focused_os_window(tree)
    assert os_window is not None, "kitty has no OS window"
    return os_window


def tab_names(kitty: WorkspaceKitty) -> list[str]:
    """Every tab of the OS window kitty acts on, in order."""
    return [tab_name(tab) for tab in acted_on(kitty.ls())["tabs"]]


def tab_bar(kitty: WorkspaceKitty) -> list[str]:
    """The tabs the tab bar shows, in order."""
    os_window_id = acted_on(kitty.ls())["id"]
    shown = parse_tree(
        cast("str", kitty.client.call(kitty.address, "ls", {"output_format": "json", "match_tab": SHOWN_TABS}))
    )
    return [tab_name(tab) for os_window in shown if os_window["id"] == os_window_id for tab in os_window["tabs"]]


def active_name(kitty: WorkspaceKitty) -> str:
    return next(tab_name(tab) for tab in acted_on(kitty.ls())["tabs"] if tab["is_active"])


def rows(kitty: WorkspaceKitty) -> list[str]:
    """The Workspace rows as `N=name`, as the Sidebar numbers them."""
    snapshot = kitty.workspaces.os_window(None)
    assert snapshot is not None, "kitty has no OS window"
    return [f"{row.index}={row.name}" for row in workspace_rows(snapshot)]


def focus(kitty: WorkspaceKitty, name: str) -> None:
    tab_id = next(tab["id"] for tab in acted_on(kitty.ls())["tabs"] if tab_name(tab) == name)
    kitty.client.call(kitty.address, "focus-tab", {"match": f"id:{tab_id}"})


@skip_unless_live_workspaces
class LiveTabMovesTest(LiveKittyTestCase):
    def reproduced_layout(self) -> WorkspaceKitty:
        """A private kitty holding the reproduced layout, on alpha."""
        kitty = self.enterContext(private_kitty())
        kitty.add_recipe(ALPHA, 1)
        kitty.add_recipe(BETA, 2)
        kitty.add_recipe(GAMMA, 1)
        for name in (ALPHA, BETA, GAMMA):
            kitty.workspaces.switch_to(name)
        self.assertTrue(wait_until(lambda: len(tab_names(kitty)) == 5), tab_names(kitty))
        focus(kitty, SH)
        kitty.action("move_tab_forward")
        self.assertTrue(wait_until(lambda: tab_names(kitty)[-1] == SH), tab_names(kitty))
        kitty.workspaces.switch_to(ALPHA)
        self.assertTrue(wait_until(lambda: tab_bar(kitty) == [f"{ALPHA} 1", SH]), tab_bar(kitty))
        return kitty

    def go_to_first_beta_tab(self, kitty: WorkspaceKitty, *, close_sh: bool) -> None:
        """Switch to `beta proj` and focus its first tab, after closing the tab of no Workspace if `close_sh`."""
        if close_sh:
            focus(kitty, SH)
            kitty.action("close_tab")
            self.assertTrue(wait_until(lambda: SH not in tab_names(kitty)), tab_names(kitty))
        kitty.workspaces.switch_to(BETA)
        self.assertTrue(wait_until(lambda: active_name(kitty).startswith(BETA)), active_name(kitty))
        focus(kitty, f"{BETA} 1")
        self.assertTrue(wait_until(lambda: active_name(kitty) == f"{BETA} 1"), active_name(kitty))

    def move(self, kitty: WorkspaceKitty, direction: str, *, kitten: bool) -> list[str]:
        """Move the active tab with the kitten or kitty's own action; the tab bar once it changed."""
        before = tab_bar(kitty)
        if kitten:
            kitty.kitten(KITTEN_SUBCOMMANDS[direction])
        else:
            kitty.action(KITTY_ACTIONS[direction])
        self.assertTrue(wait_until(lambda: tab_bar(kitty) != before), f"the {direction} move left {before}")
        return tab_bar(kitty)

    def test_the_reproduced_move_keeps_workspace_order(self) -> None:
        kitty = self.reproduced_layout()
        order = [f"1={ALPHA}", f"2={BETA}", f"3={GAMMA}"]
        self.assertEqual(rows(kitty), order)

        self.assertEqual(self.move(kitty, FORWARD, kitten=True), [SH, f"{ALPHA} 1"])

        self.assertEqual(rows(kitty), order)
        self.assertEqual(active_name(kitty), f"{ALPHA} 1")
        self.assertLogClean(kitty)

    def test_moves_inside_a_multi_tab_workspace_match_kittys_own_in_the_tab_bar(self) -> None:
        kitten, own = self.reproduced_layout(), self.reproduced_layout()
        moves = (FORWARD, FORWARD, FORWARD, BACKWARD, BACKWARD, BACKWARD, BACKWARD)
        for with_sh in (True, False):
            for kitty in (kitten, own):
                self.go_to_first_beta_tab(kitty, close_sh=not with_sh)
            order = rows(kitten)
            for step, direction in enumerate(moves):
                with self.subTest(with_sh=with_sh, step=step, direction=direction):
                    self.assertEqual(self.move(kitten, direction, kitten=True), self.move(own, direction, kitten=False))
                    self.assertEqual(active_name(kitten), active_name(own))
                    self.assertEqual(rows(kitten), order)
        self.assertLogClean(kitten)


if __name__ == "__main__":
    unittest.main()

"""Move planner: the moves for the reproduced renumbering, wrapping at both ends, tabs of no Workspace and a lone tab.

Every plan is checked the way the user sees it: run with kitty's own moves
(kitty_move), the tab bar ends as kitty's own single move leaves it and
Workspace order is unchanged.
"""

from __future__ import annotations

import unittest

from kitty_workspaces.tab_move_planner import (
    BarTab,
    TabBarState,
    TabMove,
    kitty_move,
    plan_move,
    workspace_order,
)
from kitty_workspaces.workspace_order import Direction

FORWARD = Direction.NEXT
BACKWARD = Direction.PREVIOUS


def bar(*tabs: tuple[str | None, bool], active: int) -> TabBarState:
    """Tabs with ids 1, 2, … from (Workspace, shown) pairs; `active` is a tab id."""
    return TabBarState(tuple(BarTab(n, ws, shown) for n, (ws, shown) in enumerate(tabs, start=1)), active)


def ids(tabs: tuple[BarTab, ...]) -> list[int]:
    return [tab.tab_id for tab in tabs]


def shown(tabs: tuple[BarTab, ...]) -> list[int]:
    return [tab.tab_id for tab in tabs if tab.shown]


def run_plan(state: TabBarState, moves: tuple[TabMove, ...]) -> tuple[BarTab, ...]:
    tabs = state.tabs
    for move in moves:
        tabs = kitty_move(tabs, move)
    return tabs


# The reproduction: one-tab alpha, `beta proj` (2 tabs), gamma, the startup tab sh moved to the far end; on alpha.
ALPHA, BETA, GAMMA = "alpha", "beta proj", "gamma"
REPRODUCED = bar((ALPHA, True), (BETA, False), (BETA, False), (GAMMA, False), (None, True), active=1)


class KittyMoveTest(unittest.TestCase):
    """The reference model against what a private kitty 0.51.1 did."""

    def test_the_reproduced_move_carries_alpha_past_every_hidden_tab(self) -> None:
        after = kitty_move(REPRODUCED.tabs, TabMove(1, FORWARD))
        self.assertEqual(ids(after), [2, 3, 4, 5, 1])
        self.assertEqual(workspace_order(after), (BETA, GAMMA, ALPHA))

    def test_wrapping_backward_lands_after_the_last_shown_tab(self) -> None:
        # [beta* | beta | gamma | sh | alpha] on beta, backward: [beta | gamma | sh | beta* | alpha].
        state = bar((BETA, True), (BETA, True), (GAMMA, False), (None, True), (ALPHA, False), active=1)
        self.assertEqual(ids(kitty_move(state.tabs, TabMove(1, BACKWARD))), [2, 3, 4, 1, 5])


class PlanMoveTest(unittest.TestCase):
    def assertLikeKittyKeepingOrder(self, state: TabBarState, direction: Direction) -> tuple[BarTab, ...]:
        """The plan for `state` ends with kitty's own tab bar and unchanged Workspace order; the tabs after it."""
        after = run_plan(state, plan_move(state, direction))
        self.assertEqual(shown(after), shown(kitty_move(state.tabs, TabMove(state.active, direction))))
        self.assertEqual(workspace_order(after), workspace_order(state.tabs))
        return after

    def test_the_reproduced_case_moves_the_tab_of_no_workspace_backward_instead(self) -> None:
        self.assertEqual(plan_move(REPRODUCED, FORWARD), (TabMove(5, BACKWARD),))
        after = self.assertLikeKittyKeepingOrder(REPRODUCED, FORWARD)
        self.assertEqual(ids(after), [5, 1, 2, 3, 4])
        self.assertEqual(shown(after), [5, 1])

    def test_a_move_past_no_hidden_tab_is_kittys_own(self) -> None:
        state = bar((None, True), (ALPHA, True), (BETA, False), active=2)
        for direction in (FORWARD, BACKWARD):
            with self.subTest(direction=direction):
                self.assertEqual(plan_move(state, direction), (TabMove(2, direction),))

    def test_wrapping_forward_from_the_last_shown_tab(self) -> None:
        # [sh | gamma | beta*] wraps beta to the front: kitty's own would carry it past gamma, so sh moves forward.
        state = bar((None, True), (GAMMA, False), (BETA, True), active=3)
        self.assertEqual(plan_move(state, FORWARD), (TabMove(1, FORWARD),))
        self.assertEqual(ids(self.assertLikeKittyKeepingOrder(state, FORWARD)), [2, 3, 1])

    def test_wrapping_backward_from_the_first_shown_tab(self) -> None:
        # On the first of beta's tabs, wrapping backward passes beta's second tab, then sh across gamma.
        state = bar((ALPHA, False), (BETA, True), (BETA, True), (GAMMA, False), (None, True), active=2)
        self.assertEqual(plan_move(state, BACKWARD), (TabMove(2, FORWARD), TabMove(5, BACKWARD)))
        self.assertEqual(ids(self.assertLikeKittyKeepingOrder(state, BACKWARD)), [1, 3, 5, 2, 4])

    def test_wrapping_past_shown_tabs_alone_is_kittys_own(self) -> None:
        state = bar((None, True), (BETA, True), (BETA, True), (ALPHA, False), active=3)
        self.assertEqual(plan_move(state, FORWARD), (TabMove(3, FORWARD),))

    def test_a_tab_of_no_workspace_moves_as_kitty_moves_it(self) -> None:
        # On sh, the bar shows gamma (switched to last) too; sh passes alpha and beta, which numbers nothing.
        state = bar((None, True), (ALPHA, False), (BETA, False), (GAMMA, True), active=1)
        for direction in (FORWARD, BACKWARD):
            with self.subTest(direction=direction):
                self.assertEqual(plan_move(state, direction), (TabMove(1, direction),))
                self.assertLikeKittyKeepingOrder(state, direction)

    def test_a_single_shown_tab_has_nothing_to_do(self) -> None:
        state = bar((ALPHA, True), (BETA, False), active=1)
        for direction in (FORWARD, BACKWARD):
            with self.subTest(direction=direction):
                self.assertEqual(plan_move(state, direction), ())

    def test_a_workspace_split_by_hidden_tabs_trades_by_the_move_keeping_order(self) -> None:
        # [beta* | gamma | beta]: kitty's own forward puts gamma first; beta's second tab moving backward does not.
        state = bar((BETA, True), (GAMMA, False), (BETA, True), active=1)
        self.assertEqual(plan_move(state, FORWARD), (TabMove(3, BACKWARD),))
        self.assertLikeKittyKeepingOrder(state, FORWARD)

    def test_every_move_in_a_workspace_keeps_order(self) -> None:
        layouts = (
            ((None, True), (ALPHA, False), (BETA, True), (BETA, True), (BETA, True), (GAMMA, False)),
            ((ALPHA, False), (BETA, True), (BETA, True), (GAMMA, False), (None, True)),
            ((ALPHA, False), (BETA, True), (None, True), (BETA, True), (GAMMA, False), (None, True)),
        )
        for layout in layouts:
            for active in (n for n, (_, is_shown) in enumerate(layout, start=1) if is_shown):
                for direction in (FORWARD, BACKWARD):
                    with self.subTest(layout=layout, active=active, direction=direction):
                        self.assertLikeKittyKeepingOrder(bar(*layout, active=active), direction)


if __name__ == "__main__":
    unittest.main()

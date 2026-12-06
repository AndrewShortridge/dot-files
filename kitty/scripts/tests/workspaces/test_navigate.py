"""Navigation use case: next/previous/select N switch the Workspace of the OS window kitty acts on."""

from __future__ import annotations

import unittest

from kitty_workspaces import navigate
from kitty_workspaces.fakes import FakeWorkspaces, snapshot
from kitty_workspaces.workspace_order import Direction


def workspaces_on(active: str | None) -> FakeWorkspaces:
    """kitty acting on an OS window with Workspaces alpha, beta, gamma and a plain tab."""
    return FakeWorkspaces({None: snapshot("alpha", "beta", None, "gamma", active=active)})


class NavigateTest(unittest.TestCase):
    def test_next_and_previous_move_along_workspace_order(self) -> None:
        for direction, expected in ((Direction.NEXT, "gamma"), (Direction.PREVIOUS, "alpha")):
            with self.subTest(direction=direction):
                workspaces = workspaces_on(active="beta")
                navigate.step(workspaces, direction)
                self.assertEqual(workspaces.calls, [("switch_to", expected)])

    def test_next_from_a_tab_of_no_workspace_goes_to_the_first(self) -> None:
        workspaces = workspaces_on(active=None)
        navigate.step(workspaces, Direction.NEXT)
        self.assertEqual(workspaces.calls, [("switch_to", "alpha")])

    def test_select_switches_to_the_numbered_workspace(self) -> None:
        workspaces = workspaces_on(active="alpha")
        navigate.select(workspaces, 3)
        self.assertEqual(workspaces.calls, [("switch_to", "gamma")])

    def test_select_out_of_range_or_of_the_active_workspace_does_nothing(self) -> None:
        for number in (0, 2, 4):
            with self.subTest(number=number):
                workspaces = workspaces_on(active="beta")
                navigate.select(workspaces, number)
                self.assertEqual(workspaces.calls, [])

    def test_does_nothing_without_an_os_window(self) -> None:
        workspaces = FakeWorkspaces({})
        navigate.step(workspaces, Direction.NEXT)
        self.assertEqual(workspaces.calls, [])


if __name__ == "__main__":
    unittest.main()

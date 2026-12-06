"""Sidebar placement: one Sidebar per kitty, shown, hidden or moved to the OS window kitty acts on."""

from __future__ import annotations

import unittest
from typing import Literal

from kitty_workspaces import sidebar_dock
from kitty_workspaces.fakes import FakeWorkspaces, snapshot

SIDEBAR_ID = 7
DOCKED_ID = 100

Where = Literal["here", "elsewhere", "hidden"]


def kitty(sidebar: Where) -> FakeWorkspaces:
    """kitty acting on one OS window, with a second OS window; the Sidebar in one of them or in neither."""
    here = snapshot("a", active="a", sidebar=SIDEBAR_ID if sidebar == "here" else None)
    elsewhere = snapshot("b", active="b", sidebar=SIDEBAR_ID if sidebar == "elsewhere" else None)
    if sidebar == "hidden":
        return FakeWorkspaces({None: here}, docked_id=DOCKED_ID)
    return FakeWorkspaces(
        {None: here, SIDEBAR_ID: here if sidebar == "here" else elsewhere}, sidebars=[SIDEBAR_ID], docked_id=DOCKED_ID
    )


class ShowTest(unittest.TestCase):
    def test_docks_the_sidebar_when_kitty_has_none(self) -> None:
        workspaces = kitty("hidden")
        sidebar_dock.show(workspaces)
        self.assertEqual(workspaces.calls, [("dock_sidebar",)])

    def test_never_moves_closes_or_adds_a_sidebar(self) -> None:
        for sidebar in ("here", "elsewhere"):
            with self.subTest(sidebar=sidebar):
                workspaces = kitty(sidebar)
                sidebar_dock.show(workspaces)
                self.assertEqual(workspaces.calls, [])


class ToggleTest(unittest.TestCase):
    def test_docks_a_hidden_sidebar_here(self) -> None:
        workspaces = kitty("hidden")
        sidebar_dock.toggle(workspaces)
        self.assertEqual(workspaces.calls, [("dock_sidebar",)])

    def test_hides_the_sidebar_of_this_os_window(self) -> None:
        workspaces = kitty("here")
        sidebar_dock.toggle(workspaces)
        self.assertEqual(workspaces.calls, [("close_window", SIDEBAR_ID)])

    def test_moves_the_sidebar_of_another_os_window_here(self) -> None:
        workspaces = kitty("elsewhere")
        sidebar_dock.toggle(workspaces)
        self.assertEqual(workspaces.calls, [("close_window", SIDEBAR_ID), ("dock_sidebar",)])
        self.assertEqual(workspaces.sidebar_window_ids(), (DOCKED_ID,))

    def test_closes_every_stray_sidebar(self) -> None:
        workspaces = FakeWorkspaces({None: snapshot("a", sidebar=7)}, sidebars=[7, 9])
        sidebar_dock.toggle(workspaces)
        self.assertEqual(workspaces.calls, [("close_window", 7), ("close_window", 9)])


class MoveHereTest(unittest.TestCase):
    def test_the_sidebar_of_this_os_window_stays(self) -> None:
        workspaces = kitty("here")
        self.assertEqual(sidebar_dock.move_here(workspaces), SIDEBAR_ID)
        self.assertEqual(workspaces.calls, [])

    def test_a_hidden_sidebar_is_docked_here(self) -> None:
        workspaces = kitty("hidden")
        self.assertEqual(sidebar_dock.move_here(workspaces), DOCKED_ID)
        self.assertEqual(workspaces.calls, [("dock_sidebar",)])

    def test_the_sidebar_of_another_os_window_moves_here(self) -> None:
        workspaces = kitty("elsewhere")
        self.assertEqual(sidebar_dock.move_here(workspaces), DOCKED_ID)
        self.assertEqual(workspaces.calls, [("close_window", SIDEBAR_ID), ("dock_sidebar",)])


if __name__ == "__main__":
    unittest.main()

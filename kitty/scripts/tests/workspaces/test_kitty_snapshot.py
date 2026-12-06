"""Snapshot adapter: which OS window of the `ls` tree is read, and each tab's Workspace."""

from __future__ import annotations

import unittest

from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import Tab
from kitty_workspaces.domain import OSWindowSnapshot, TabSnapshot
from kitty_workspaces.fakes import sidebar_window
from kitty_workspaces.kitty_snapshot import os_window_snapshot

SIDEBAR_ID = 99
SIDEBAR = sidebar_window(SIDEBAR_ID)


def workspaces(snapshot: OSWindowSnapshot | None) -> tuple[str | None, ...] | None:
    return None if snapshot is None else tuple(t.workspace for t in snapshot.tabs)


def focused(*tabs: Tab) -> OSWindowSnapshot | None:
    """The snapshot of a lone focused OS window holding `tabs`."""
    return os_window_snapshot([os_window(1, *tabs, focused=True)], window_id=None)


class SelectionTest(unittest.TestCase):
    tree = [
        os_window(1, tab(1, window(1, "a"), active=True), last_focused=True),
        os_window(2, tab(2, window(2, "b"), active=True), focused=True),
        os_window(3, tab(3, window(3, "c"), active=True)),
    ]

    def test_reads_the_os_window_containing_the_given_window(self) -> None:
        self.assertEqual(workspaces(os_window_snapshot(self.tree, window_id=3)), ("c",))

    def test_a_window_id_that_is_nowhere_reads_nothing(self) -> None:
        self.assertIsNone(os_window_snapshot(self.tree, window_id=42))

    def test_without_a_window_reads_the_focused_os_window(self) -> None:
        self.assertEqual(workspaces(os_window_snapshot(self.tree, window_id=None)), ("b",))

    def test_falls_back_to_the_last_focused_os_window_when_none_is_focused(self) -> None:
        tree = [
            os_window(1, tab(1, window(1, "a"), active=True)),
            os_window(2, tab(2, window(2, "b"), active=True), last_focused=True),
        ]
        self.assertEqual(workspaces(os_window_snapshot(tree, window_id=None)), ("b",))

    def test_reads_nothing_when_no_os_window_was_ever_focused(self) -> None:
        self.assertIsNone(os_window_snapshot([os_window(1, tab(1, window(1, "a"), active=True))], window_id=None))
        self.assertIsNone(os_window_snapshot([], window_id=None))


class TabWorkspaceTest(unittest.TestCase):
    def test_a_tab_belongs_to_its_active_windows_workspace(self) -> None:
        self.assertEqual(workspaces(focused(tab(1, window(1, "a"), window(2, "b", active=True), active=True))), ("b",))

    def test_an_active_window_outside_any_workspace_defers_to_the_first_window_in_one(self) -> None:
        # A split made without --cwd=current has session_name '' yet sits in the Workspace's tab.
        split = tab(1, window(1), window(2, "a"), window(3, "b"), window(4, active=True), active=True)
        self.assertEqual(workspaces(focused(split)), ("a",))

    def test_a_tab_without_sessions_belongs_to_no_workspace(self) -> None:
        self.assertEqual(workspaces(focused(tab(1, window(1, active=True), window(2), active=True))), (None,))

    def test_dock_windows_never_decide_a_tabs_workspace(self) -> None:
        tagged_dock = window(98, "z", active=True)
        self.assertEqual(workspaces(focused(tab(1, window(1), docks=(SIDEBAR, tagged_dock), active=True))), (None,))
        self.assertEqual(workspaces(focused(tab(1, window(1, "a"), docks=(tagged_dock,), active=True))), ("a",))

    def test_the_active_workspace_is_the_active_tabs_and_the_sidebar_is_found_in_any_tab(self) -> None:
        snapshot = focused(
            tab(1, window(1, "a", active=True)),
            tab(2, window(2, "b", active=True), active=True),
            tab(3, window(3, active=True), docks=(SIDEBAR,)),
        )
        expected = OSWindowSnapshot(
            tabs=(TabSnapshot("a"), TabSnapshot("b"), TabSnapshot(None)),
            active_workspace="b",
            sidebar_window_id=SIDEBAR_ID,
        )
        self.assertEqual(snapshot, expected)

    def test_no_active_workspace_when_the_active_tab_belongs_to_none(self) -> None:
        snapshot = focused(tab(1, window(1, "a", active=True)), tab(2, window(2, active=True), active=True))
        self.assertEqual(snapshot, OSWindowSnapshot(tabs=(TabSnapshot("a"), TabSnapshot(None)), active_workspace=None))


class SidebarFocusTest(unittest.TestCase):
    def test_the_sidebar_is_focused_when_kitty_reports_it_focused(self) -> None:
        for focused_sidebar in (False, True):
            with self.subTest(focused_sidebar=focused_sidebar):
                sidebar = window(SIDEBAR_ID, active=focused_sidebar, user_vars=SIDEBAR["user_vars"])
                shell = window(1, "a", active=not focused_sidebar)
                snapshot = focused(tab(1, shell, docks=(sidebar,), active=True))
                self.assertEqual(snapshot, OSWindowSnapshot((TabSnapshot("a"),), "a", SIDEBAR_ID, focused_sidebar))

    def test_no_sidebar_is_never_focused(self) -> None:
        snapshot = focused(tab(1, window(1, "a", active=True), active=True))
        self.assertEqual(snapshot, OSWindowSnapshot(tabs=(TabSnapshot("a"),), active_workspace="a"))


if __name__ == "__main__":
    unittest.main()

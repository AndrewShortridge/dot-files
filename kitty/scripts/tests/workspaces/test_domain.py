"""Workspace model: Workspace order, tab counts and the active Workspace."""

from __future__ import annotations

import unittest

from kitty_workspaces.domain import WorkspaceRow, active_row, new_name_problem, visible_tab_count, workspace_rows
from kitty_workspaces.fakes import snapshot


class WorkspaceRowsTest(unittest.TestCase):
    def test_orders_by_first_tab_position_not_by_name(self) -> None:
        rows = workspace_rows(snapshot("zeta", "alpha", "zeta", "mid", "alpha"))
        self.assertEqual([(row.index, row.name) for row in rows], [(1, "zeta"), (2, "alpha"), (3, "mid")])

    def test_counts_tabs_per_workspace_wherever_they_sit(self) -> None:
        rows = workspace_rows(snapshot("a", "b", "a", "c", "a", "b"))
        self.assertEqual({row.name: row.tab_count for row in rows}, {"a": 3, "b": 2, "c": 1})

    def test_marks_only_the_active_workspace(self) -> None:
        rows = workspace_rows(snapshot("a", "b", "c", active="b"))
        self.assertEqual([row.name for row in rows if row.is_active], ["b"])
        self.assertEqual(active_row(rows), rows[1])

    def test_no_row_is_active_when_the_active_window_has_no_workspace(self) -> None:
        rows = workspace_rows(snapshot("a", None, "b", active=None))
        self.assertIsNone(active_row(rows))

    def test_excludes_tabs_without_a_workspace(self) -> None:
        rows = workspace_rows(snapshot(None, "a", None, "a", active="a"))
        self.assertEqual(rows, (WorkspaceRow(name="a", index=1, is_active=True, tab_count=2),))

    def test_an_os_window_without_workspaces_has_no_rows(self) -> None:
        for tabs in ((), (None, None)):
            with self.subTest(tabs=tabs):
                self.assertEqual(workspace_rows(snapshot(*tabs)), ())


class VisibleTabCountTest(unittest.TestCase):
    def test_counts_the_active_workspaces_tabs_and_tabs_of_no_workspace(self) -> None:
        self.assertEqual(visible_tab_count(snapshot(None, "a", "b", "a", None, "b", active="a")), 4)

    def test_is_unknown_on_a_tab_of_no_workspace(self) -> None:
        # kitty then also shows the tabs of the Workspace switched to last, which `ls` does not tell.
        self.assertIsNone(visible_tab_count(snapshot(None, "a", None, active=None)))


class NewNameTest(unittest.TestCase):
    def test_accepts_1_to_64_safe_characters(self) -> None:
        for name in ("a", "proj", "my-proj_2.0", "_scratch", "9", "a" * 64):
            with self.subTest(name=name):
                self.assertIsNone(new_name_problem(name))

    def test_refuses_anything_else_saying_what_a_name_may_hold(self) -> None:
        for name in ("", "a" * 65, "my proj", "a/b", "$HOME", "é", ".", ".hidden", "-1", "--help", "a\n"):
            with self.subTest(name=name):
                problem = new_name_problem(name)
                assert problem is not None
                self.assertIn("A-Z a-z 0-9 . _ -", problem)


if __name__ == "__main__":
    unittest.main()

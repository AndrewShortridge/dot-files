"""Workspace order: the next, previous and Nth Workspace."""

from __future__ import annotations

import unittest

from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.workspace_order import Direction, neighbour, numbered


def rows(*names: str, active: str | None = None) -> tuple[WorkspaceRow, ...]:
    return tuple(
        WorkspaceRow(name=name, index=index, is_active=name == active, tab_count=1)
        for index, name in enumerate(names, start=1)
    )


def name_of(row: WorkspaceRow | None) -> str | None:
    return None if row is None else row.name


class NeighbourTest(unittest.TestCase):
    def test_moves_one_workspace_along_workspace_order(self) -> None:
        workspaces = rows("a", "b", "c", active="b")
        self.assertEqual(name_of(neighbour(workspaces, Direction.NEXT)), "c")
        self.assertEqual(name_of(neighbour(workspaces, Direction.PREVIOUS)), "a")

    def test_wraps_at_both_ends(self) -> None:
        self.assertEqual(name_of(neighbour(rows("a", "b", "c", active="c"), Direction.NEXT)), "a")
        self.assertEqual(name_of(neighbour(rows("a", "b", "c", active="a"), Direction.PREVIOUS)), "c")

    def test_without_an_active_workspace_goes_to_the_first_or_last(self) -> None:
        workspaces = rows("a", "b", "c")
        self.assertEqual(name_of(neighbour(workspaces, Direction.NEXT)), "a")
        self.assertEqual(name_of(neighbour(workspaces, Direction.PREVIOUS)), "c")

    def test_a_single_workspace_stays_put(self) -> None:
        for direction in Direction:
            with self.subTest(direction=direction):
                self.assertEqual(name_of(neighbour(rows("a", active="a"), direction)), "a")

    def test_no_workspaces_means_nowhere_to_go(self) -> None:
        for direction in Direction:
            with self.subTest(direction=direction):
                self.assertIsNone(neighbour((), direction))


class NumberedTest(unittest.TestCase):
    def test_picks_the_workspace_with_that_number(self) -> None:
        workspaces = rows("a", "b", "c", active="a")
        self.assertEqual([name_of(numbered(workspaces, number)) for number in (1, 2, 3)], ["a", "b", "c"])

    def test_out_of_range_numbers_select_nothing(self) -> None:
        workspaces = rows("a", "b", "c")
        for number in (0, 4, 9, -1):
            with self.subTest(number=number):
                self.assertIsNone(numbered(workspaces, number))


if __name__ == "__main__":
    unittest.main()

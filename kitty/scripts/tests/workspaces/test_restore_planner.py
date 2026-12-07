"""Restore planner: Workspaces open from their snapshots, tabs go back to their OS windows, the Sidebar to its own,
and the active Workspace is switched to last."""

from __future__ import annotations

import unittest

from kitty_workspaces.restore_planner import DockSidebar, MoveTab, OpenSnapshot, SwitchTo, plan_restore
from kitty_workspaces.snapshot_index import OSWindowGroup, SnapshotIndex


class OneOSWindowTest(unittest.TestCase):
    def test_workspaces_open_in_workspace_order_then_the_sidebar_docks_and_the_active_one_is_switched_to(self) -> None:
        index = SnapshotIndex((OSWindowGroup(("alpha", "beta", "gamma"), has_sidebar=True),), "beta")

        steps = plan_restore(index, {"alpha": (0, 0), "beta": (0,), "gamma": (0,)}.get)

        self.assertEqual(
            steps,
            (OpenSnapshot("alpha"), OpenSnapshot("beta"), OpenSnapshot("gamma"), DockSidebar(0), SwitchTo("beta")),
        )

    def test_a_workspace_without_its_snapshot_file_is_skipped(self) -> None:
        index = SnapshotIndex((OSWindowGroup(("alpha", "beta", "gamma")),), "alpha")

        steps = plan_restore(index, {"alpha": (0,), "gamma": (0,)}.get)

        self.assertEqual(steps, (OpenSnapshot("alpha"), OpenSnapshot("gamma"), SwitchTo("alpha")))

    def test_no_switch_when_the_active_workspace_did_not_open_or_there_was_none(self) -> None:
        for active in ("beta", None):
            with self.subTest(active=active):
                index = SnapshotIndex((OSWindowGroup(("alpha", "beta")),), active)
                self.assertEqual(plan_restore(index, {"alpha": (0,)}.get), (OpenSnapshot("alpha"),))

    def test_an_empty_index_restores_nothing(self) -> None:
        self.assertEqual(plan_restore(SnapshotIndex((), None), {"alpha": (0,)}.get), ())


class SeveralOSWindowsTest(unittest.TestCase):
    def test_a_later_group_s_workspaces_open_after_the_first_s_and_move_to_their_os_window(self) -> None:
        index = SnapshotIndex((OSWindowGroup(("alpha",)), OSWindowGroup(("gamma", "beta"))), "gamma")

        steps = plan_restore(index, {"alpha": (0, 0), "beta": (1,), "gamma": (1, 1)}.get)

        self.assertEqual(
            steps,
            (
                OpenSnapshot("alpha"),
                OpenSnapshot("gamma"),
                OpenSnapshot("beta"),
                MoveTab("gamma", 0, 1),
                MoveTab("gamma", 1, 1),
                MoveTab("beta", 0, 1),
                SwitchTo("gamma"),
            ),
        )

    def test_a_split_workspace_moves_only_its_tabs_of_the_later_group(self) -> None:
        index = SnapshotIndex((OSWindowGroup(("alpha", "beta")), OSWindowGroup(("beta",))), "alpha")

        steps = plan_restore(index, {"alpha": (0,), "beta": (0, 1, 0, 1)}.get)

        self.assertEqual(
            steps,
            (
                OpenSnapshot("alpha"),
                OpenSnapshot("beta"),
                MoveTab("beta", 1, 1),
                MoveTab("beta", 3, 1),
                SwitchTo("alpha"),
            ),
        )

    def test_the_sidebar_docks_in_the_later_group_that_held_it_after_the_moves(self) -> None:
        index = SnapshotIndex(
            (OSWindowGroup(("alpha",)), OSWindowGroup(("beta",)), OSWindowGroup(("gamma",), has_sidebar=True)),
            "beta",
        )

        steps = plan_restore(index, {"alpha": (0,), "beta": (1,), "gamma": (2,)}.get)

        self.assertEqual(
            steps,
            (
                OpenSnapshot("alpha"),
                OpenSnapshot("beta"),
                OpenSnapshot("gamma"),
                MoveTab("beta", 0, 1),
                MoveTab("gamma", 0, 2),
                DockSidebar(2),
                SwitchTo("beta"),
            ),
        )

    def test_a_sidebar_group_with_no_tab_coming_back_docks_it_in_the_first_os_window(self) -> None:
        index = SnapshotIndex((OSWindowGroup(("alpha",)), OSWindowGroup(("gone",), has_sidebar=True)), None)

        steps = plan_restore(index, {"alpha": (0,)}.get)

        self.assertEqual(steps, (OpenSnapshot("alpha"), DockSidebar(0)))

    def test_a_snapshot_without_group_marks_stays_in_the_first_os_window(self) -> None:
        # A snapshot written before OS windows were recorded, under a version-1 index read as one group.
        index = SnapshotIndex((OSWindowGroup(("alpha",)), OSWindowGroup(("beta",))), None)

        self.assertEqual(
            plan_restore(index, {"alpha": (0,), "beta": (0, 0)}.get), (OpenSnapshot("alpha"), OpenSnapshot("beta"))
        )


if __name__ == "__main__":
    unittest.main()

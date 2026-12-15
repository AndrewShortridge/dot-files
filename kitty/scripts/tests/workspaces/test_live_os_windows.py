"""Live tests: Workspaces and the Sidebar come back in the OS windows they were in after a restart.

Each test runs its own private kitty with the Sidebar auto-start watcher, as
the user's kitty.conf has (live_support: OS windows show for a moment). Its
runtime and state dirs are private, so the user's Main kitty and snapshots
are never touched. A restart is a second kitty started on the same config,
runtime and state dirs (test_live_snapshots). Runs only with WORKSPACES_LIVE=1
in a Wayland session.
"""

from __future__ import annotations

import os
import signal
import unittest
from collections.abc import Sequence
from typing import Final

from kitty_remote.live_testing import QUIET_S, RC, settled, wait_until
from kitty_remote.tree import OSWindow
from kitty_workspaces.kitten_command import SIDEBAR_TOGGLE
from kitty_workspaces.snapshot_files import INDEX_FILE
from kitty_workspaces.snapshot_index import OSWindowGroup, SnapshotIndex, SnapshotIndexError, parse_index
from live_support import (
    ALPHA,
    BETA,
    GAMMA,
    LiveWorkspaceTestCase,
    WorkspaceKitty,
    active_tab,
    private_kitty,
    sidebar_placements,
    tab_sessions,
)
from test_live_snapshots import kill_hard, kitty_pid, snapshots_dir, started_again

_RESTORE_TIMEOUT_S: Final = 10.0
_EXPECTED_GROUPS: Final = (OSWindowGroup((ALPHA,)), OSWindowGroup((BETA, GAMMA, ALPHA), has_sidebar=True))
"""alpha's first tab in the first OS window; beta, gamma and alpha's second tab in the second, with the Sidebar."""


def os_window_workspaces(tree: Sequence[OSWindow]) -> list[list[tuple[str, int]]]:
    """Per OS window holding a Workspace's tab: its Workspaces in Workspace order, each with its number of tabs there."""
    found: list[list[tuple[str, int]]] = []
    for os_window in tree:
        counts: dict[str, int] = {}
        for tab in os_window["tabs"]:
            for name in tab_sessions(tab) - {""}:
                counts[name] = counts.get(name, 0) + 1
        if counts:
            found.append(list(counts.items()))
    return found


def sidebar_os_windows(tree: Sequence[OSWindow]) -> list[int]:
    """The index in `tree` of the OS window of each Sidebar."""
    ids = [os_window["id"] for os_window in tree]
    return [ids.index(os_window_id) for os_window_id, _ in sidebar_placements(tree)]


def read_index(kitty: WorkspaceKitty) -> SnapshotIndex | None:
    try:
        return parse_index((snapshots_dir(kitty) / INDEX_FILE).read_text())
    except (FileNotFoundError, SnapshotIndexError):
        return None


class OSWindowRestoreTest(LiveWorkspaceTestCase):
    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(autostart_sidebar=True))
        self.kitty.add_recipe(ALPHA, 2)
        self.kitty.add_recipe(BETA, 2)
        self.kitty.add_recipe(GAMMA, 1)

    def spread_over_two_os_windows(self) -> None:
        """alpha in the first OS window, beta and gamma in a second, alpha's second tab moved there, and the Sidebar."""
        first = self.os_window()["id"]
        self.sidebar_docked_in(first)
        self.open(ALPHA)
        second = self.open_os_window()
        self.open(BETA, GAMMA)
        moved = next(
            tab["id"] for tab in self.kitty.ls()[0]["tabs"] if tab_sessions(tab) == {ALPHA} and tab["is_active"]
        )
        target = self.os_window()["tabs"][0]["id"]
        self.kitty.client.call(self.kitty.address, "detach-tab", {"match": f"id:{moved}", "target_tab": f"id:{target}"})
        self.assertTrue(wait_until(lambda: len(self.kitty.ls()[0]["tabs"]) == 2), "alpha's tab did not move")
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.sidebar_docked_in(second)
        self.open(GAMMA)
        self.assertEqual(os_window_workspaces(self.kitty.ls()), [[(ALPHA, 1)], [(BETA, 2), (GAMMA, 1), (ALPHA, 1)]])
        expected = SnapshotIndex(_EXPECTED_GROUPS, GAMMA)

        def indexed() -> tuple[tuple[OSWindowGroup, ...], str | None] | None:
            found = read_index(self.kitty)
            return None if found is None else (found.os_windows, found.active)

        self.assertTrue(
            wait_until(lambda: indexed() == (expected.os_windows, expected.active)),
            f"the snapshot index stayed {indexed()}",
        )
        settled(lambda: sorted(path.stat().st_mtime_ns for path in snapshots_dir(self.kitty).iterdir()), QUIET_S)

    def assertRestored(self, again: WorkspaceKitty) -> None:
        """Two OS windows with the same Workspaces in the same order, alpha split over both, the Sidebar in the second."""
        expected = [[(ALPHA, 1)], [(BETA, 2), (GAMMA, 1), (ALPHA, 1)]]
        restored = wait_until(lambda: os_window_workspaces(again.ls()) == expected, _RESTORE_TIMEOUT_S)
        self.assertTrue(restored, f"OS windows came back as {os_window_workspaces(again.ls())}")
        tree = settled(again.ls, QUIET_S)
        self.assertEqual(os_window_workspaces(tree), expected, "the OS windows did not stay as restored")
        self.assertEqual(len(tree), 2, "an OS window too many")
        with self.subTest("the Sidebar is in the second OS window"):
            self.assertEqual(settled(lambda: sidebar_os_windows(again.ls()), QUIET_S), [1])
        with self.subTest("gamma is the active Workspace"):
            self.assertEqual(tab_sessions(active_tab(again.ls()[1])), {GAMMA})
        with self.subTest("the restore's index records the same OS windows"):
            self.assertTrue(
                wait_until(lambda: (read_index(again) or SnapshotIndex((), None)).os_windows == _EXPECTED_GROUPS)
            )
        self.assertLogClean(again)

    def test_a_first_start_auto_starts_the_sidebar_in_the_first_os_window(self) -> None:
        self.assertEqual(settled(lambda: sidebar_os_windows(self.kitty.ls()), QUIET_S), [0])
        self.assertLogClean(self.kitty)

    def test_a_killed_kitty_comes_back_in_both_os_windows_with_the_sidebar_in_the_second(self) -> None:
        self.spread_over_two_os_windows()

        kill_hard(self.kitty)
        with started_again(self.kitty) as again:
            self.assertRestored(again)

    def test_a_kitty_ended_by_a_signal_keeps_every_os_window_s_workspaces(self) -> None:
        # A logout or a shutdown ends kitty with a signal: its OS windows close, and nothing is closed on purpose.
        self.spread_over_two_os_windows()

        os.kill(kitty_pid(self.kitty), signal.SIGTERM)
        self.assertTrue(wait_until(lambda: not RC.is_listening(self.kitty.address), 5.0), "kitty did not end")
        self.assertEqual((read_index(self.kitty) or SnapshotIndex((), None)).os_windows, _EXPECTED_GROUPS)
        with started_again(self.kitty) as again:
            self.assertRestored(again)


if __name__ == "__main__":
    unittest.main()

"""Live Workspace recency: `g 0` (the Workspace kitten's `last`) after switches by keys, the Sidebar and a restart.

Each test runs its own private kitty (live_support), a Main kitty of its own
private dirs. `g 0` is run as the leader chord runs it, through the kitten
action. Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import unittest
from collections.abc import Mapping
from typing import Final, cast

from kitty_remote.live_testing import QUIET_S, RC, settled, wait_until
from kitty_workspaces.kitten_command import LAST, NEXT, SIDEBAR_TOGGLE
from live_support import ALPHA, BETA, GAMMA, LiveWorkspaceTestCase, WorkspaceKitty
from test_live_snapshots import index, kill_hard, started_again, state_files, workspace_names

_RESTORE_TIMEOUT_S: Final = 10.0


def recency_order(kitty: WorkspaceKitty) -> list[str]:
    """The Workspaces of the snapshot index's recency, from least to most recent; empty without an index."""
    found = index(kitty)
    recency = cast("Mapping[str, Mapping[str, int]]", {} if found is None else found.get("recency", {}))
    return sorted(recency, key=lambda name: recency[name]["activated_at"])


class LastWorkspaceTest(LiveWorkspaceTestCase):
    def go_last(self, expected: str) -> None:
        self.kitty.kitten(LAST)
        self.assertTrue(
            wait_until(lambda: self.active_workspace() == expected),
            f"`g 0` went to {self.active_workspace()}, not {expected}",
        )

    def focus_tab(self, tab_id: int) -> None:
        RC.call(self.kitty.address, "focus-tab", {"match": f"id:{tab_id}"})

    def click_sidebar_row(self, sidebar: int, name: str) -> None:
        """Click the Sidebar's row of `name`: the SGR mouse report kitty writes to the Sidebar's tty for a left click."""
        lines = self.kitty.screen_text(sidebar).split("\n")
        y = next(index for index, line in enumerate(lines) if name in line) + 1
        report = f"\x1b[<0;2;{y}M\x1b[<0;2;{y}m"
        RC.call(self.kitty.address, "send-text", {"match": f"id:{sidebar}", "data": f"text:{report}"})

    def test_g_0_follows_switches_by_keys_and_by_the_sidebar(self) -> None:
        self.open(ALPHA, BETA, GAMMA, ALPHA)
        self.kitty.kitten(SIDEBAR_TOGGLE)
        sidebar = self.sidebar_docked_in(self.os_window()["id"])
        self.assertTrue(wait_until(lambda: GAMMA in self.kitty.screen_text(sidebar)), "the Sidebar shows no gamma")

        self.kitty.kitten(NEXT)  # `g n`: alpha -> beta
        self.assertTrue(wait_until(lambda: self.active_workspace() == BETA), "`g n` did not reach beta")
        self.click_sidebar_row(sidebar, GAMMA)
        self.assertTrue(wait_until(lambda: self.active_workspace() == GAMMA), "the Sidebar click did not reach gamma")

        self.go_last(BETA)
        self.go_last(GAMMA)
        self.assertLogClean(self.kitty)

    def test_switching_windows_inside_one_workspace_leaves_g_0_unchanged(self) -> None:
        self.open(ALPHA, BETA)
        first, second = self.tabs_of(BETA)
        self.kitty.action("launch", "--location=vsplit", "--cwd=current")
        split = self.kitty.active_window()
        assert split is not None, "the split has no window"
        (shell,) = (window["id"] for window in self.active_tab()["windows"] if window["id"] != split)

        for step in (
            lambda: self.kitty.focus_window(shell),
            lambda: self.kitty.focus_window(split),
            lambda: self.focus_tab(first),
            lambda: self.focus_tab(second),
        ):
            step()
            self.assertEqual(self.active_workspace(), BETA)

        self.go_last(ALPHA)
        self.go_last(BETA)

    def test_after_kill_9_g_0_goes_to_the_workspace_active_before_the_last_one(self) -> None:
        # A restore opens the Workspaces in Workspace order (alpha, beta, gamma) and switches to alpha last:
        # without the saved recency, `g 0` would go to gamma.
        self.open(ALPHA, BETA, GAMMA, BETA, ALPHA)
        self.assertTrue(
            wait_until(lambda: recency_order(self.kitty) == [GAMMA, BETA, ALPHA]),
            f"the snapshot index holds the recency {recency_order(self.kitty)}",
        )

        kill_hard(self.kitty)
        with started_again(self.kitty) as again:
            self.assertTrue(wait_until(lambda: workspace_names(again) == [ALPHA, BETA, GAMMA], _RESTORE_TIMEOUT_S))
            self.assertTrue(wait_until(lambda: self.workspace_of(again) == ALPHA), "the restore did not end on alpha")
            # The first pass after the restore loads the saved recency (BURST_S after the restore's changes).
            settled(lambda: state_files(again), QUIET_S)

            again.kitten(LAST)

            self.assertTrue(
                wait_until(lambda: self.workspace_of(again) == BETA), f"`g 0` went to {self.workspace_of(again)}"
            )
            self.assertLogClean(again)

    def test_g_0_with_a_single_open_workspace_does_nothing_and_shows_no_error(self) -> None:
        self.open(ALPHA, BETA)
        self.close_active_workspace()  # beta, the most recent other Workspace, is now closed
        self.open(ALPHA)
        windows = settled(self.kitty.window_ids, QUIET_S)

        self.kitty.kitten(LAST)

        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows, "a window (an error?) opened or closed")
        self.assertEqual(self.active_workspace(), ALPHA)
        self.assertLogClean(self.kitty)

    @staticmethod
    def workspace_of(kitty: WorkspaceKitty) -> str | None:
        snapshot = kitty.workspaces.os_window(None)
        return None if snapshot is None else snapshot.active_workspace


if __name__ == "__main__":
    unittest.main()

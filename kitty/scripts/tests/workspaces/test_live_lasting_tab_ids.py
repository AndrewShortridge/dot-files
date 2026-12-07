"""Live Lasting tab id tests: ids assigned in a private Main kitty, kept across `kill -9`, dropped with `g x`.

Each test runs its own private kitty (live_support: an OS window shows for a
moment) with private runtime and state dirs, so it is a Main kitty of its own
and the user's Main kitty and snapshots are never touched. A restart is a
second kitty started on the same dirs (test_live_snapshots.started_again).
Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final, cast

from kitty_remote.live_testing import QUIET_S, settled, wait_until
from kitty_remote.tree import OSWindow, dock_window_ids
from kitty_workspaces.kitten_command import CLOSE
from kitty_workspaces.snapshot_writer import LASTING_TAB_ID_VAR
from live_support import ALPHA, BETA, GAMMA, LiveWorkspaceTestCase, WorkspaceKitty, tab_sessions
from test_live_snapshots import index, kill_hard, started_again, state_files

FRESH: Final = "fresh"
"""An Ad-hoc Workspace: it has no recipe."""
_RESTORE_TIMEOUT_S: Final = 10.0

TabIds = tuple[str | None, ...]
"""The Lasting tab id each window of a tab carries, docks left out; None for a window carrying none."""


def tab_ids(tree: Sequence[OSWindow]) -> list[tuple[str | None, TabIds]]:
    """Every tab of `tree` in order: its Workspace (None for none) and its windows' ids."""
    found: list[tuple[str | None, TabIds]] = []
    for os_window in tree:
        for tab in os_window["tabs"]:
            docks = dock_window_ids(tab)
            sessions = tab_sessions(tab) - {""}
            ids = tuple(w["user_vars"].get(LASTING_TAB_ID_VAR) for w in tab["windows"] if w["id"] not in docks)
            found.append((next(iter(sessions)) if len(sessions) == 1 else None, ids))
    return found


def workspace_tab_ids(kitty: WorkspaceKitty) -> dict[str, list[TabIds]]:
    """Each Workspace's tabs' ids, in tab order."""
    workspaces: dict[str, list[TabIds]] = {}
    for workspace, ids in tab_ids(kitty.ls()):
        if workspace is not None:
            workspaces.setdefault(workspace, []).append(ids)
    return workspaces


def settled_ids(kitty: WorkspaceKitty) -> dict[str, list[str]]:
    """Each Workspace's tab ids once every window of every Workspace tab carries its tab's one id."""

    def all_set() -> bool:
        tabs = [ids for tabs in workspace_tab_ids(kitty).values() for ids in tabs]
        return all(ids and ids[0] and len(set(ids)) == 1 for ids in tabs)

    assert wait_until(all_set), f"windows still lack ids: {workspace_tab_ids(kitty)}"
    return {name: [cast("str", ids[0]) for ids in tabs] for name, tabs in workspace_tab_ids(kitty).items()}


def indexed_ids(kitty: WorkspaceKitty) -> dict[str, list[str]] | None:
    """The Lasting tab ids of the snapshot index, by Workspace; None while there is no index."""
    found = index(kitty)
    if found is None:
        return None
    return cast("dict[str, list[str]]", found.get("lasting_tab_ids", {}))


class LastingTabIdTest(LiveWorkspaceTestCase):
    def wait_for_indexed(self, expected: dict[str, list[str]]) -> None:
        self.assertTrue(
            wait_until(lambda: indexed_ids(self.kitty) == expected), f"index ids: {indexed_ids(self.kitty)}"
        )

    def test_every_workspace_tab_gets_an_id_after_one_pass_and_a_new_tab_or_window_at_the_next(self) -> None:
        self.open(ALPHA, BETA)

        ids = settled_ids(self.kitty)

        self.assertEqual(sorted(ids), [ALPHA, BETA])
        self.assertEqual([len(tabs) for tabs in ids.values()], [2, 2])
        every = [lasting_tab_id for tabs in ids.values() for lasting_tab_id in tabs]
        self.assertEqual(len(set(every)), len(every), "two tabs share an id")
        with self.subTest("the tab of no Workspace carries none"):
            self.assertEqual([found for workspace, found in tab_ids(self.kitty.ls()) if workspace is None], [(None,)])

        self.kitty.action("new_tab_with_cwd")
        self.kitty.action("launch", "--location=vsplit", "--cwd=current")
        self.assertTrue(wait_until(lambda: len(workspace_tab_ids(self.kitty)[BETA]) == 3))

        after = settled_ids(self.kitty)

        self.assertEqual(after[ALPHA], ids[ALPHA])
        self.assertEqual(after[BETA][:2], ids[BETA])
        self.assertNotIn(after[BETA][2], every)
        self.assertEqual(len(workspace_tab_ids(self.kitty)[BETA][2]), 2, "the split window is missing")
        self.wait_for_indexed(after)
        self.assertLogClean(self.kitty)

    def test_a_killed_kitty_restores_each_tab_with_the_id_it_had(self) -> None:
        self.open(ALPHA)
        self.kitty.action("new_tab_with_cwd")
        self.kitty.workspaces.create(FRESH, str(self.kitty.config_dir))
        self.kitty.action("launch", "--location=vsplit", "--cwd=current")
        self.assertTrue(wait_until(lambda: len(workspace_tab_ids(self.kitty).get(FRESH, [()])[0]) == 2))
        before = settled_ids(self.kitty)
        self.assertEqual([len(before[ALPHA]), len(before[FRESH])], [3, 1])
        self.wait_for_indexed(before)
        settled(lambda: state_files(self.kitty), QUIET_S)

        kill_hard(self.kitty)
        with started_again(self.kitty) as again:
            restored = wait_until(lambda: sorted(workspace_tab_ids(again)) == [ALPHA, FRESH], _RESTORE_TIMEOUT_S)
            self.assertTrue(restored, f"restored: {workspace_tab_ids(again)}")

            self.assertEqual(settled_ids(again), before)
            self.assertEqual(workspace_tab_ids(again)[FRESH], [(before[FRESH][0],) * 2])
            self.assertLogClean(again)

    def test_g_x_drops_a_workspace_ids_from_the_index(self) -> None:
        self.open(ALPHA, BETA)
        ids = settled_ids(self.kitty)
        self.wait_for_indexed(ids)

        self.kitty.kitten(CLOSE)

        self.assertTrue(wait_until(lambda: BETA not in workspace_tab_ids(self.kitty)), f"{BETA} stayed open")
        self.wait_for_indexed({ALPHA: ids[ALPHA]})

    def test_a_kitty_that_is_not_the_main_kitty_assigns_no_id(self) -> None:
        self.open(ALPHA)
        settled_ids(self.kitty)

        with started_again(self.kitty, log_name="second.log") as second:
            second.workspaces.switch_to(GAMMA)
            self.assertTrue(wait_until(lambda: GAMMA in workspace_tab_ids(second)), "gamma never opened")

            tabs = settled(lambda: tab_ids(second.ls()), 3 * QUIET_S)

            self.assertEqual([ids for _, ids in tabs], [(None,)] * len(tabs))
            self.assertLogClean(second)

"""Snapshot pass: kitty's objects in, snapshot files out; the `ls` fallback when kitty's internals moved; the restore."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import SESSION_SKIP_VAR, KittyObjectReader
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.snapshot_fakes import FakeKittyBoss, FakeKittyWindow, FakeMainLoop, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import INDEX_FILE, SnapshotFiles
from kitty_workspaces.snapshot_index import OSWindowGroup, SnapshotIndex, index_text, parse_index
from kitty_workspaces.snapshot_pass import SnapshotKeeper
from kitty_workspaces.transports import BossTransport


def two_workspaces() -> FakeKittyBoss:
    """kitty acting on a tab of no Workspace, then alpha (two tabs, the second split) and beta."""
    return kitty_boss(
        [
            kitty_tab(1, "", 1),
            kitty_tab(2, "alpha", 2),
            kitty_tab(3, "beta", 3, title="logs", layout="stack"),
            kitty_tab(4, "alpha", 4, 5, active=1),
        ]
    )


class RecordingRestorer:
    def __init__(self) -> None:
        self.steps: list[tuple[str, ...]] = []

    def open_snapshot(self, path: Path) -> None:
        self.steps.append(("open", path.name))

    def move_tab(self, tab_id: int, next_to_window: int | None) -> None:
        self.steps.append(
            ("move tab", str(tab_id), "to a new OS window" if next_to_window is None else str(next_to_window))
        )

    def dock_sidebar(self, next_to_window: int) -> None:
        self.steps.append(("dock sidebar", str(next_to_window)))

    def switch_to(self, name: str) -> None:
        self.steps.append(("switch", name))


class KeeperTestCase(unittest.TestCase):
    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)
        self.loop = FakeMainLoop()

    def keeper(self, boss: FakeKittyBoss) -> SnapshotKeeper:
        return SnapshotKeeper(
            KittyObjectReader(boss), lambda: LsReader(BossTransport(boss)), SnapshotFiles(self.directory), self.loop.arm
        )

    def files(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in sorted(self.directory.iterdir())}

    def inodes(self) -> dict[str, int]:
        return {path.name: path.stat().st_ino for path in self.directory.iterdir()}


class PassTest(KeeperTestCase):
    def test_a_pass_writes_each_open_workspace_and_the_index(self) -> None:
        self.keeper(two_workspaces()).run_pass()

        files = self.files()
        self.assertEqual(sorted(files), ["alpha.kitty-session", "beta.kitty-session", INDEX_FILE])
        self.assertEqual(parse_index(files[INDEX_FILE]), SnapshotIndex((OSWindowGroup(("alpha", "beta")),), None))
        self.assertEqual(files["alpha.kitty-session"].count("new_tab"), 2)
        self.assertIn(f"--cwd={os.getcwd()}", files["alpha.kitty-session"])
        self.assertIn("new_tab logs\nlayout stack\n", files["beta.kitty-session"])

    def test_a_reported_directory_is_used_and_a_skipped_window_left_out(self) -> None:
        boss = two_workspaces()
        boss.os_window_map[1].tabs[3].windows.groups[1].windows[0].user_vars[SESSION_SKIP_VAR] = "1"
        keeper = self.keeper(boss)
        keeper.tracker.cwd_reported(4, "/srv/reported")

        keeper.run_pass()

        alpha = self.files()["alpha.kitty-session"]
        self.assertIn("--cwd=/srv/reported", alpha)
        self.assertNotIn('"id": 5}', alpha)

    def test_the_active_workspace_is_the_one_of_the_tab_kitty_acts_on(self) -> None:
        boss = two_workspaces()
        tab_manager = boss.os_window_map[1]
        tab_manager.active_tab = tab_manager.tabs[2]

        self.keeper(boss).run_pass()

        self.assertEqual(parse_index(self.files()[INDEX_FILE]).active, "beta")

    def test_a_pass_that_changes_nothing_writes_no_file(self) -> None:
        boss = two_workspaces()
        keeper = self.keeper(boss)
        keeper.run_pass()
        inodes = self.inodes()

        keeper.tracker.cwd_reported(2, os.getcwd())
        keeper.run_pass()

        self.assertEqual(self.inodes(), inodes)

    def test_a_workspace_closed_while_kitty_runs_loses_its_snapshot(self) -> None:
        boss = two_workspaces()
        keeper = self.keeper(boss)
        keeper.run_pass()

        boss.os_window_map[1].tabs[2:3] = []
        keeper.run_pass()

        files = self.files()
        self.assertNotIn("beta.kitty-session", files)
        self.assertEqual(parse_index(files[INDEX_FILE]).workspaces, ("alpha",))

    def test_workspaces_closing_with_kitty_keep_their_snapshots(self) -> None:
        boss = two_workspaces()
        keeper = self.keeper(boss)
        keeper.run_pass()
        before = self.files()

        boss.os_window_map[1].tabs.clear()
        keeper.run_pass()

        self.assertEqual(self.files(), before)

    def test_a_confirmed_quit_writes_the_change_made_just_before_it(self) -> None:
        boss = two_workspaces()
        keeper = self.keeper(boss)
        keeper.run_pass()

        boss.os_window_map[1].tabs.append(kitty_tab(9, "beta", 9))
        keeper.tracker.tab_bar_changed()
        keeper.tracker.quit_confirmed()

        self.assertEqual(self.files()["beta.kitty-session"].count("new_tab"), 2)


class FallbackTest(KeeperTestCase):
    def test_the_object_reader_reports_moved_internals_on_stderr(self) -> None:
        boss = two_workspaces()
        # A kitty whose Tab no longer has the attribute.
        del boss.os_window_map[1].tabs[1].current_layout

        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(KittyInternalsChanged):
            KittyObjectReader(boss).read()
        self.assertIn("kitty's tab and window internals changed (FakeKittyTab has no current_layout", stderr.getvalue())

    def test_the_ls_fallback_writes_what_the_object_reader_writes(self) -> None:
        self.keeper(two_workspaces()).run_pass()
        expected = self.files()
        for path in self.directory.iterdir():
            path.unlink()
        boss = two_workspaces()
        broken: FakeKittyWindow = boss.os_window_map[1].tabs[0].windows.groups[0].windows[0]
        del broken.created_in_session_name

        with redirect_stderr(io.StringIO()):
            keeper = self.keeper(boss)
            keeper.run_pass()
            boss.os_window_map[1].tabs[3].windows.groups.pop()
            keeper.run_pass()

        self.assertEqual(self.files()[INDEX_FILE], expected[INDEX_FILE])
        self.assertEqual(self.files()["beta.kitty-session"], expected["beta.kitty-session"])
        self.assertNotIn('"id": 5}', self.files()["alpha.kitty-session"])


class RestoreTest(KeeperTestCase):
    def restore(self, opened: FakeKittyBoss | None = None) -> list[tuple[str, ...]]:
        """The restore's steps, with kitty as `opened` once the Workspaces are open (two_workspaces by default)."""
        restorer = RecordingRestorer()
        keeper = self.keeper(opened or two_workspaces())
        index = keeper.read_index()
        if index is not None:
            keeper.restore(restorer, index)
        return restorer.steps

    def write(self, index: SnapshotIndex, snapshots: dict[str, str]) -> None:
        (self.directory / INDEX_FILE).write_text(index_text(index))
        for name, text in snapshots.items():
            (self.directory / f"{name}.kitty-session").write_text(text)

    def test_the_workspaces_of_the_index_open_in_order_from_their_snapshots_then_the_active_one(self) -> None:
        index = SnapshotIndex((OSWindowGroup(("beta proj", "gone", "alpha")),), "beta proj")
        self.write(index, {"alpha": "new_tab\n", "beta proj": "new_tab\n"})

        self.assertEqual(
            self.restore(),
            [("open", "beta proj.kitty-session"), ("open", "alpha.kitty-session"), ("switch", "beta proj")],
        )

    def test_tabs_of_later_os_windows_move_there_and_the_sidebar_docks_in_its_own(self) -> None:
        index = SnapshotIndex(
            (OSWindowGroup(("alpha", "beta")), OSWindowGroup(("beta", "gamma"), has_sidebar=True)), "gamma"
        )
        self.write(
            index,
            {
                "alpha": "new_tab\n",
                "beta": "new_tab\n\nnew_tab\n# os_window 1\n",
                "gamma": "new_tab\n# os_window 1\nnew_tab\n# os_window 1\n",
            },
        )
        # kitty once every Workspace is open in its first OS window, after kitty's start-up tab.
        opened = kitty_boss(
            [
                kitty_tab(1, "", 1),
                kitty_tab(2, "alpha", 2),
                kitty_tab(3, "beta", 3),
                kitty_tab(4, "beta", 4, 5),
                kitty_tab(6, "gamma", 6),
                kitty_tab(7, "gamma", 7),
            ]
        )

        self.assertEqual(
            self.restore(opened),
            [
                ("open", "alpha.kitty-session"),
                ("open", "beta.kitty-session"),
                ("open", "gamma.kitty-session"),
                ("move tab", "4", "to a new OS window"),
                ("move tab", "6", "4"),
                ("move tab", "7", "4"),
                ("dock sidebar", "4"),
                ("switch", "gamma"),
            ],
        )

    def test_a_sidebar_of_the_first_os_window_docks_there(self) -> None:
        self.write(SnapshotIndex((OSWindowGroup(("alpha",), has_sidebar=True),), None), {"alpha": "new_tab\n"})

        self.assertEqual(self.restore(), [("open", "alpha.kitty-session"), ("dock sidebar", "1")])

    def test_without_an_index_nothing_is_restored(self) -> None:
        self.assertEqual(self.restore(), [])

    def test_an_unreadable_index_is_refused_and_logged_and_the_next_pass_replaces_it(self) -> None:
        (self.directory / INDEX_FILE).write_text('{"version": 99, "min_version": 99}')

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(self.restore(), [])
        self.assertIn("restore skipped, the snapshot index is refused", stderr.getvalue())

        self.keeper(two_workspaces()).run_pass()
        self.assertEqual(parse_index(self.files()[INDEX_FILE]).workspaces, ("alpha", "beta"))


if __name__ == "__main__":
    unittest.main()

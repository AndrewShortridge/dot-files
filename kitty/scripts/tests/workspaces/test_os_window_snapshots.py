"""Snapshots across OS windows: the pass records each OS window group, the Sidebar's group and each tab's group;
a tab moving to another OS window rewrites its Workspace's snapshot; closing one OS window while another stays
discards only the Workspaces that ended with it; the writer's group marks read back."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.restore_planner import MoveTab, OpenSnapshot, plan_restore
from kitty_workspaces.snapshot_fakes import FakeKittyBoss, FakeMainLoop, dock_sidebar, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import INDEX_FILE, SnapshotFiles
from kitty_workspaces.snapshot_index import OSWindowGroup, parse_index
from kitty_workspaces.snapshot_pass import SnapshotKeeper
from kitty_workspaces.snapshot_writer import TabCapture, WindowCapture, snapshot_text, tab_os_windows
from kitty_workspaces.transports import BossTransport


def two_os_windows() -> FakeKittyBoss:
    """alpha and beta in the first OS window, beta's second tab and gamma in the second, which holds the Sidebar."""
    boss = kitty_boss(
        [kitty_tab(1, "", 1), kitty_tab(2, "alpha", 2), kitty_tab(3, "beta", 3)],
        [kitty_tab(4, "beta", 4), kitty_tab(5, "gamma", 5)],
    )
    dock_sidebar(boss.os_window_map[2], 99)
    return boss


def capture(os_window: int) -> TabCapture:
    return TabCapture(
        title=None,
        layout="tall",
        enabled_layouts=("tall",),
        layout_state="{}",
        windows=(WindowCapture(window_id=1, cwd="/tmp"),),
        active_window=0,
        last_focused_at=0.0,
        os_window=os_window,
    )


class OSWindowPassTest(unittest.TestCase):
    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)

    def keeper(self, boss: FakeKittyBoss) -> SnapshotKeeper:
        files = SnapshotFiles(self.directory)
        return SnapshotKeeper(KittyObjectReader(boss), lambda: LsReader(BossTransport(boss)), files, FakeMainLoop().arm)

    def files(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in sorted(self.directory.iterdir())}

    def test_the_index_records_each_os_window_its_workspaces_and_the_sidebar(self) -> None:
        self.keeper(two_os_windows()).run_pass()

        index = parse_index(self.files()[INDEX_FILE])
        self.assertEqual(
            index.os_windows, (OSWindowGroup(("alpha", "beta")), OSWindowGroup(("beta", "gamma"), has_sidebar=True))
        )

    def test_a_split_workspace_s_snapshot_says_which_tab_was_in_which_os_window(self) -> None:
        self.keeper(two_os_windows()).run_pass()

        files = self.files()
        self.assertEqual(tab_os_windows(files["beta.kitty-session"]), (0, 1))
        self.assertEqual(tab_os_windows(files["alpha.kitty-session"]), (0,))
        self.assertEqual(tab_os_windows(files["gamma.kitty-session"]), (1,))

    def test_the_ls_fallback_records_the_same_groups(self) -> None:
        self.keeper(two_os_windows()).run_pass()
        expected = self.files()
        for path in self.directory.iterdir():
            path.unlink()
        boss = two_os_windows()
        keeper = SnapshotKeeper(
            LsReader(BossTransport(boss)),
            lambda: LsReader(BossTransport(boss)),
            SnapshotFiles(self.directory),
            FakeMainLoop().arm,
        )

        keeper.run_pass()

        self.assertEqual(self.files(), expected)

    def test_a_tab_moved_to_another_os_window_rewrites_its_workspace_s_snapshot(self) -> None:
        boss = two_os_windows()
        keeper = self.keeper(boss)
        keeper.run_pass()

        moved = boss.os_window_map[1].tabs.pop(1)
        boss.os_window_map[2].tabs.append(moved)
        keeper.run_pass()

        self.assertEqual(tab_os_windows(self.files()["alpha.kitty-session"]), (1,))
        self.assertEqual(parse_index(self.files()[INDEX_FILE]).os_windows[1].workspaces, ("beta", "gamma", "alpha"))

    def test_closing_an_os_window_while_another_stays_discards_only_workspaces_that_ended_with_it(self) -> None:
        boss = two_os_windows()
        keeper = self.keeper(boss)
        keeper.run_pass()

        del boss.os_window_map[2]
        keeper.run_pass()

        files = self.files()
        self.assertNotIn("gamma.kitty-session", files, "gamma ended while kitty kept running: closed on purpose")
        self.assertEqual(tab_os_windows(files["beta.kitty-session"]), (0,), "beta keeps the tab it still has")
        self.assertEqual(parse_index(files[INDEX_FILE]).os_windows, (OSWindowGroup(("alpha", "beta")),))

    def test_kitty_ending_keeps_every_snapshot_and_the_index(self) -> None:
        boss = two_os_windows()
        keeper = self.keeper(boss)
        keeper.run_pass()
        before = self.files()

        del boss.os_window_map[2]
        boss.os_window_map[1].tabs.clear()
        keeper.run_pass()

        self.assertEqual(self.files(), before)

    def test_the_written_index_and_snapshots_plan_a_restore_into_both_os_windows(self) -> None:
        self.keeper(two_os_windows()).run_pass()
        files = self.files()

        def snapshot_tabs(name: str) -> tuple[int, ...] | None:
            text = files.get(f"{name}.kitty-session")
            return None if text is None else tab_os_windows(text)

        steps = plan_restore(parse_index(files[INDEX_FILE]), snapshot_tabs)

        self.assertEqual(
            [step for step in steps if isinstance(step, (OpenSnapshot, MoveTab))],
            [
                OpenSnapshot("alpha"),
                OpenSnapshot("beta"),
                OpenSnapshot("gamma"),
                MoveTab("beta", 1, 1),
                MoveTab("gamma", 0, 1),
            ],
        )


class GroupMarkTest(unittest.TestCase):
    def test_marks_read_back_per_tab_and_a_first_group_tab_has_none(self) -> None:
        text = snapshot_text([capture(0), capture(2), capture(0), capture(1)])

        self.assertEqual(tab_os_windows(text), (0, 2, 0, 1))
        self.assertEqual(text.count("# os_window"), 2)

    def test_a_snapshot_of_one_os_window_is_unchanged_by_groups(self) -> None:
        self.assertNotIn("os_window", snapshot_text([capture(0), capture(0)]))

    def test_a_tab_title_never_reads_as_a_mark(self) -> None:
        titled = TabCapture(
            title="# os_window 3",
            layout="tall",
            enabled_layouts=("tall",),
            layout_state="{}",
            windows=(WindowCapture(window_id=1, cwd="/tmp"),),
            active_window=0,
            last_focused_at=0.0,
        )

        self.assertEqual(tab_os_windows(snapshot_text([titled])), (0,))


if __name__ == "__main__":
    unittest.main()

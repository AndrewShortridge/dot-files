"""Workspace watcher: kitty's events reach the Main kitty's change tracker and never raise into kitty.

The row step every kitty runs on tab-bar changes is tested in test_sidebar_push.
"""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

import kitty_workspaces_watcher as watcher
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.main_kitty import MainKittyLock
from kitty_workspaces.snapshot_fakes import FakeMainLoop, WindowRef, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import INDEX_FILE, SnapshotFiles
from kitty_workspaces.snapshot_pass import MainKitty, SnapshotKeeper
from kitty_workspaces_reports import WindowReportStore


class SnapshotEventsTest(unittest.TestCase):
    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)
        self.loop = FakeMainLoop()
        boss = kitty_boss([kitty_tab(1, "alpha", 1)])
        reader = KittyObjectReader(boss)
        self.keeper = SnapshotKeeper(reader, lambda: reader, SnapshotFiles(self.directory), self.loop.arm)
        lock = MainKittyLock(self.directory / "main.lock")
        self.assertTrue(lock.take())
        self.addCleanup(lock.release)
        patcher = mock.patch.object(watcher, "_main_kitty", MainKitty(lock, self.keeper))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_shell_integration_reports_reach_the_main_kittys_change_tracker(self) -> None:
        watcher.on_cwd_change(object(), WindowRef(1), {"cwd": "/srv", "host": ""})
        watcher.on_cmd_startstop(object(), WindowRef(1), {"is_start": True, "cmdline": "make", "exit_status": 0})
        watcher.on_cmd_startstop(object(), WindowRef(2), {"is_start": True, "cmdline": "ls", "exit_status": 0})
        watcher.on_cmd_startstop(object(), WindowRef(2), {"is_start": False, "cmdline": "ls", "exit_status": 0})

        self.assertEqual(dict(self.keeper.tracker.reported_cwds), {1: "/srv"})
        self.assertEqual(dict(self.keeper.tracker.commands), {1: "make"})

    def test_a_tab_bar_change_writes_the_snapshots_a_burst_later(self) -> None:
        watcher.on_tab_bar_dirty(object(), object(), {"tab_manager": object()})
        self.assertFalse((self.directory / INDEX_FILE).exists())

        self.loop.advance(1.0)

        self.assertTrue((self.directory / "alpha.kitty-session").exists())

    def test_only_a_confirmed_quit_writes_the_snapshots_at_once(self) -> None:
        watcher.on_quit(object(), object(), {"confirmed": False})
        self.assertFalse((self.directory / INDEX_FILE).exists())

        watcher.on_quit(object(), object(), {"confirmed": True})

        self.assertTrue((self.directory / "alpha.kitty-session").exists())


class NotMainKittyTest(unittest.TestCase):
    def test_a_kitty_that_is_not_the_main_kitty_keeps_shell_reports_for_g_s_and_writes_nothing(self) -> None:
        reports = WindowReportStore()
        stderr = io.StringIO()
        with redirect_stderr(stderr), mock.patch.object(watcher, "PROCESS_REPORTS", reports):
            watcher.on_cwd_change(object(), WindowRef(1), {"cwd": "/srv"})
            watcher.on_cmd_startstop(object(), WindowRef(1), {"is_start": True, "cmdline": "make"})
            watcher.on_cwd_change(object(), WindowRef(2), {"cwd": "/tmp"})
            watcher.on_quit(object(), object(), {"confirmed": True})
            self.assertEqual((dict(reports.cwds), dict(reports.commands)), ({1: "/srv", 2: "/tmp"}, {1: "make"}))

            watcher.on_cmd_startstop(object(), WindowRef(1), {"is_start": False, "cmdline": "make"})
            watcher.on_close(object(), WindowRef(2), {})

        self.assertEqual((dict(reports.cwds), dict(reports.commands)), ({1: "/srv"}, {}))
        self.assertEqual(stderr.getvalue(), "")

    def test_a_load_outside_kitty_is_reported_not_raised(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            watcher.on_load(mock.Mock(spec=[]), {})

        self.assertIn("kitty's tab and window internals changed", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

"""Workspace watcher: kitty's events reach the Main kitty's change tracker and the Agent table, never raising into kitty.

The row step every kitty runs on tab-bar changes is tested in test_sidebar_push.
"""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from collections.abc import Generator
from contextlib import contextmanager, redirect_stderr
from pathlib import Path
from typing import Final
from unittest import mock

import kitty_workspaces_watcher as watcher
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.main_kitty import MainKittyLock
from kitty_workspaces.snapshot_fakes import FakeMainLoop, WindowRef, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import INDEX_FILE, SnapshotFiles
from kitty_workspaces.snapshot_pass import MainKitty, SnapshotKeeper
from kitty_workspaces_agents import AgentRecord, AgentState, AgentTable, agent_clock
from kitty_workspaces_reports import WindowReportStore
from notification_fakes import FakeKitty, FakeOldNotificationCommand, notification
from program_status_probe import program_status_record

BLOCKED: Final = program_status_record("blocked", kind="permission", app="omp", msg="Allow?")
"""A `blocked` record as kitty 0.51.1 tells the watcher."""


@contextmanager
def no_process_started() -> Generator[mock.Mock]:
    """Every way to start or read a process fails while this lasts; the mock it gives tells whether one was tried."""
    refused = mock.Mock(side_effect=AssertionError("the handler started or read a process"))
    with (
        mock.patch.object(subprocess, "Popen", refused),
        mock.patch.object(os, "posix_spawn", refused),
        mock.patch.object(os, "fork", refused),
        mock.patch.object(os, "tcgetpgrp", refused),
        mock.patch.object(os, "readlink", refused),
        mock.patch("builtins.open", refused),
    ):
        yield refused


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

    def test_program_status_changes_reach_the_agent_table_with_no_process_started_or_read(self) -> None:
        agents = AgentTable()
        stderr = io.StringIO()
        before = agent_clock()
        with (
            redirect_stderr(stderr),
            mock.patch.object(watcher, "PROCESS_AGENTS", agents),
            no_process_started() as refused,
        ):
            # WindowRef has an id and nothing else: any other read of the window would print an AttributeError.
            watcher.on_program_status_change(object(), WindowRef(7), {"program_status": [BLOCKED]})
            watcher.on_program_status_change(object(), WindowRef(8), {"program_status": [BLOCKED]})
            watcher.on_program_status_change(object(), WindowRef(8), {"program_status": []})
        after = agent_clock()

        self.assertEqual(dict(agents.held), {7: AgentRecord(AgentState.BLOCKED, "permission", "Allow?", "", "omp")})
        self.assertEqual(list(agents.entered), [7])
        self.assertTrue(before <= agents.entered[7] <= after, "the time it was told, on the Agent table's clock")
        self.assertEqual(stderr.getvalue(), "")
        refused.assert_not_called()

    def test_a_closed_window_leaves_the_agent_table(self) -> None:
        agents = AgentTable()
        stderr = io.StringIO()
        with redirect_stderr(stderr), mock.patch.object(watcher, "PROCESS_AGENTS", agents):
            watcher.on_program_status_change(object(), WindowRef(7), {"program_status": [BLOCKED]})
            watcher.on_close(object(), WindowRef(7), {})

        self.assertEqual((dict(agents.held), dict(agents.entered)), ({}, {}))
        self.assertEqual(stderr.getvalue(), "")

    def test_a_load_outside_kitty_is_reported_not_raised(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            watcher.on_load(mock.Mock(spec=[]), {})

        self.assertIn("kitty's tab and window internals changed", stderr.getvalue())


class WaitingNotificationEventsTest(unittest.TestCase):
    """A program status change that makes an Agent waiting in an unfocused OS window raises a notification; it is
    withdrawn when the Agent stops waiting or its window closes."""

    def setUp(self) -> None:
        self.kitty = FakeKitty()
        self.kitty.tab(1, "alpha", 7, 8, name="editor")
        self.kitty.focused_os_window = 2
        self.agents = AgentTable()
        self.stderr = io.StringIO()

    def tell(self, window_id: int, *records: object) -> None:
        """kitty calls the watcher's on_program_status_change for window `window_id` holding `records`."""
        watcher.on_program_status_change(object(), self.kitty.windows[window_id], {"program_status": list(records)})

    def test_a_waiting_agent_in_an_unfocused_os_window_raises_one_notification_with_no_process_started(self) -> None:
        with (
            redirect_stderr(self.stderr),
            mock.patch.object(watcher, "PROCESS_AGENTS", self.agents),
            mock.patch.object(watcher, "NOTIFICATIONS", self.kitty.notifications()),
            no_process_started() as refused,
        ):
            self.tell(7, BLOCKED)
            self.tell(7, BLOCKED)

        self.assertEqual(
            self.kitty.manager.sent, [notification(7, "Agent blocked: permission", "Allow?\nalpha › editor")]
        )
        self.assertEqual(
            dict(self.agents.held), {7: AgentRecord(AgentState.BLOCKED, "permission", "Allow?", "", "omp")}
        )
        self.assertEqual(self.stderr.getvalue(), "")
        refused.assert_not_called()

    def test_the_notification_is_withdrawn_when_the_agent_stops_waiting_and_when_its_window_closes(self) -> None:
        with (
            redirect_stderr(self.stderr),
            mock.patch.object(watcher, "PROCESS_AGENTS", self.agents),
            mock.patch.object(watcher, "NOTIFICATIONS", self.kitty.notifications()),
            no_process_started() as refused,
        ):
            self.tell(7, BLOCKED)
            self.tell(7, program_status_record("working", app="omp"))
            withdrawn_on_answer = list(self.kitty.manager.withdrawn)
            self.tell(7, BLOCKED)
            self.tell(8, program_status_record("done", app="omp"))
            watcher.on_close(object(), self.kitty.windows[7], {})
            watcher.on_close(object(), self.kitty.windows[7], {})

        self.assertEqual(withdrawn_on_answer, [1])
        self.assertEqual(self.kitty.manager.withdrawn, [1, 2])
        self.assertEqual([sent.channel_id for sent in self.kitty.manager.shown()], [8])
        self.assertEqual(set(self.agents.held), {8})
        self.assertEqual(self.stderr.getvalue(), "")
        refused.assert_not_called()

    def test_moved_notification_internals_are_said_once_and_the_agent_table_keeps_following(self) -> None:
        self.kitty.manager.command = FakeOldNotificationCommand
        with (
            redirect_stderr(self.stderr),
            mock.patch.object(watcher, "PROCESS_AGENTS", self.agents),
            mock.patch.object(watcher, "NOTIFICATIONS", self.kitty.notifications()),
        ):
            self.tell(7, BLOCKED)
            self.tell(8, BLOCKED)
            self.tell(7)

        self.assertEqual(self.kitty.manager.sent, [])
        self.assertEqual(set(self.agents.held), {8})
        self.assertEqual(self.stderr.getvalue().count("kitty's notification internals changed"), 1)
        self.assertNotIn("Traceback", self.stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

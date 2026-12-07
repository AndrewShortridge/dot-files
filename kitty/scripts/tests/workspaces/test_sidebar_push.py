"""Sidebar push: once per short burst of tab-bar changes, every kitty pushes its Sidebar the rows of its OS window."""

from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr
from unittest import mock

import kitty_workspaces_watcher as watcher
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.fakes import unused_kitty_pid
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.kitty_read import KittyRead
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.nudge import RowReceiver
from kitty_workspaces.row_codec import decode_rows
from kitty_workspaces.sidebar_push import ROW_MAX_WAIT_S, ROW_QUIET_S, RowBurst, RowPasses, SidebarRows, os_window_rows
from kitty_workspaces.snapshot_fakes import FakeKittyBoss, FakeMainLoop, dock_sidebar, kitty_boss, kitty_tab
from kitty_workspaces.transports import BossTransport

UID = os.getuid()
SIDEBAR_ID = 99


def two_os_windows() -> FakeKittyBoss:
    """kitty acting on OS window 1 (alpha, beta, a tab of no Workspace, beta); the Sidebar is docked in OS window 2."""
    boss = kitty_boss(
        [kitty_tab(1, "alpha", 1), kitty_tab(2, "beta", 2), kitty_tab(3, "", 3), kitty_tab(4, "beta", 4, 5)],
        [kitty_tab(5, "gamma", 6), kitty_tab(6, "delta", 7), kitty_tab(7, "gamma", 8)],
    )
    second = boss.os_window_map[2]
    second.active_tab = second.tabs[2]
    dock_sidebar(second, SIDEBAR_ID)
    return boss


SECOND_ROWS = (WorkspaceRow("gamma", 1, True, 2), WorkspaceRow("delta", 2, False, 1))


class BrokenBoss:
    """A kitty whose tab and window internals moved: no `os_window_map`, but an in-process `ls`."""

    def __init__(self, boss: FakeKittyBoss) -> None:
        self._boss = boss

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        return self._boss.call_remote_control(self_window, args)


class PushTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty_pid = unused_kitty_pid()
        self.receiver = RowReceiver(UID, self.kitty_pid)
        self.addCleanup(self.receiver.close)
        self.rows = SidebarRows(UID, self.kitty_pid)

    def pushed(self) -> tuple[WorkspaceRow, ...] | None:
        """The rows of the latest push, None when nothing was pushed."""
        message = self.receiver.drain()
        return None if message is None else decode_rows(message)


class ReadersTest(unittest.TestCase):
    def test_both_readers_find_the_sidebars_os_window(self) -> None:
        boss = two_os_windows()
        reads: dict[str, KittyRead] = {
            "kitty objects": KittyObjectReader(boss).read(),
            "ls": LsReader(BossTransport(boss)).read(),
        }
        for name, read in reads.items():
            with self.subTest(reader=name):
                self.assertEqual(read.sidebar_os_window, 1)
                tabs = read.sidebar_tabs()
                self.assertIsNotNone(tabs)
                self.assertEqual(os_window_rows(tabs or ()), SECOND_ROWS)

    def test_the_kitty_object_reader_reads_only_the_sidebars_os_window_for_the_row_step(self) -> None:
        boss = two_os_windows()
        self.enterContext(mock.patch.object(boss.os_window_map[1], "tabs", "not a tab list: reading it fails"))
        tabs = KittyObjectReader(boss).sidebar_tabs()
        self.assertEqual(os_window_rows(tabs or ()), SECOND_ROWS)

    def test_without_a_sidebar_there_are_no_sidebar_tabs(self) -> None:
        boss = kitty_boss([kitty_tab(1, "alpha", 1)])
        self.assertIsNone(KittyObjectReader(boss).sidebar_tabs())
        self.assertIsNone(LsReader(BossTransport(boss)).sidebar_tabs())

    def test_rows_are_those_the_sidebars_own_read_makes(self) -> None:
        alpha = WorkspaceRow("alpha", 1, False, 1)
        cases: dict[str, tuple[int | None, tuple[WorkspaceRow, ...]]] = {
            "the active tab in no Workspace": (1, (alpha,)),
            "the active tab in alpha": (0, (WorkspaceRow("alpha", 1, True, 1),)),
            "no active tab": (None, (alpha,)),
        }
        for name, (active, expected) in cases.items():
            with self.subTest(name):
                boss = kitty_boss([kitty_tab(1, "alpha", 1), kitty_tab(2, "", 2)])
                manager = boss.os_window_map[1]
                manager.active_tab = None if active is None else manager.tabs[active]
                read = KittyObjectReader(boss).read()
                self.assertEqual(os_window_rows(read.os_windows[0]), expected)


class SidebarRowsTest(PushTestCase):
    def test_pushes_the_rows_of_the_sidebars_os_window(self) -> None:
        self.rows.push(KittyObjectReader(two_os_windows()).read().sidebar_tabs())
        self.assertEqual(self.pushed(), SECOND_ROWS)

    def test_pushes_nothing_without_a_sidebar(self) -> None:
        self.rows.push(None)
        self.assertIsNone(self.pushed())

    def test_without_a_listening_sidebar_a_push_is_silent(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            SidebarRows(UID, unused_kitty_pid() + 1).push(())
        self.assertEqual(stderr.getvalue(), "")

    def test_a_failed_send_is_printed_not_raised(self) -> None:
        stderr = io.StringIO()
        failure = OSError(24, "Too many open files")
        with mock.patch("kitty_workspaces.sidebar_push.send_rows", side_effect=failure), redirect_stderr(stderr):
            self.rows.push(())
        self.assertIn("Too many open files", stderr.getvalue())


class RowPassesTest(PushTestCase):
    """The row step of a kitty, on its own burst timer."""

    def setUp(self) -> None:
        super().setUp()
        self.loop = FakeMainLoop()
        self.boss = two_os_windows()

    def passes(self, boss: object) -> RowPasses:
        reader = KittyObjectReader(boss)
        fallback = LsReader(BossTransport(self.boss))
        return RowPasses(reader, lambda: fallback, self.rows, self.loop.arm, self.loop.clock)

    def test_a_burst_of_tab_bar_changes_pushes_once_when_its_timer_fires(self) -> None:
        passes = self.passes(self.boss)
        for _ in range(5):
            passes.burst.changed()
        self.assertIsNone(self.pushed())

        self.loop.advance(1.0)

        self.assertEqual(self.pushed(), SECOND_ROWS)
        self.assertEqual(self.loop.timers, [])

    def test_the_latest_change_is_pushed(self) -> None:
        passes = self.passes(self.boss)
        passes.burst.changed()
        self.loop.advance(1.0)
        self.boss.os_window_map[2].tabs.pop()
        passes.burst.changed()
        self.loop.advance(1.0)
        self.assertEqual(self.pushed(), (WorkspaceRow("gamma", 1, False, 1), WorkspaceRow("delta", 2, False, 1)))

    def test_when_kitty_internals_moved_rows_come_from_ls(self) -> None:
        passes = self.passes(BrokenBoss(self.boss))
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            passes.run_pass()
            passes.run_pass()
        self.assertEqual(self.pushed(), SECOND_ROWS)
        self.assertEqual(stderr.getvalue().count("internals changed"), 1)


class RowBurstTest(unittest.TestCase):
    """The burst timer on kitty's main loop: a change every `gaps` seconds, then quiet; when the row step ran."""

    def fired_at(self, gaps: list[float]) -> list[float]:
        loop = FakeMainLoop()
        fired: list[float] = []
        burst = RowBurst(loop.arm, lambda: fired.append(round(loop.clock.now, 3)), loop.clock)
        for gap in gaps:
            loop.advance(gap)
            burst.changed()
        loop.advance(1.0)
        return fired

    def test_a_burst_runs_the_row_step_once_a_quiet_time_after_its_last_change(self) -> None:
        self.assertEqual(self.fired_at([0.0, 0.01, 0.0, 0.02, 0.01]), [round(0.04 + ROW_QUIET_S, 3)])

    def test_spaced_changes_each_run_the_row_step(self) -> None:
        expected = [round(ROW_QUIET_S + start, 3) for start in (0.0, 0.1, 0.2)]
        self.assertEqual(self.fired_at([0.0, 0.1, 0.1]), expected)

    def test_a_steady_stream_of_changes_still_runs_the_row_step_by_the_max_wait(self) -> None:
        # A change every 20 ms never leaves the 30 ms quiet time: the cap ends each burst 100 ms after its first
        # (at 0.02 s, then the change right after that push, at 0.12 s).
        fired = self.fired_at([0.02] * 15)
        self.assertEqual(fired[:2], [round(0.02 + ROW_MAX_WAIT_S, 3), round(0.12 + ROW_MAX_WAIT_S, 3)])
        self.assertTrue(
            all(later - earlier <= ROW_MAX_WAIT_S + 0.02 for earlier, later in zip(fired, fired[1:], strict=False))
        )

    def test_a_change_while_the_row_step_runs_starts_the_next_burst(self) -> None:
        loop = FakeMainLoop()
        fired: list[float] = []

        def fire() -> None:
            fired.append(loop.clock.now)
            if len(fired) == 1:
                burst.changed()

        burst = RowBurst(loop.arm, fire, loop.clock)
        burst.changed()
        loop.advance(1.0)
        self.assertEqual(len(fired), 2)


class WatcherTest(PushTestCase):
    """The watcher in a kitty that is not the Main kitty, which the test process plays."""

    def setUp(self) -> None:
        super().setUp()
        self.loop = FakeMainLoop()
        reader = KittyObjectReader(two_os_windows())
        passes = RowPasses(reader, lambda: reader, self.rows, self.loop.arm, self.loop.clock)
        for name, value in (("_main_kitty", None), ("_row_passes", passes)):
            patcher = mock.patch.object(watcher, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_tab_bar_changes_push_the_rows_a_burst_later(self) -> None:
        watcher.on_tab_bar_dirty(object(), object(), {"tab_manager": object()})
        watcher.on_tab_bar_dirty(object(), object(), {"tab_manager": object()})
        self.assertIsNone(self.pushed())

        self.loop.advance(1.0)

        self.assertEqual(self.pushed(), SECOND_ROWS)

    def test_a_failing_row_step_is_reported_not_raised(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(watcher, "_row_passes", mock.Mock(spec=[])), redirect_stderr(stderr):
            watcher.on_tab_bar_dirty(object(), object(), {"tab_manager": object()})
        self.assertIn("AttributeError", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

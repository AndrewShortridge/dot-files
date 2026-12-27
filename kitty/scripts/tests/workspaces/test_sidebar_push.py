"""Sidebar push: once per short burst of changes, every kitty pushes its Sidebar the rows of its OS window, Repo statuses included."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from pathlib import Path
from typing import Final
from unittest import mock

import kitty_workspaces_watcher as watcher
from kitty_workspaces import kitty_objects
from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.fakes import unused_kitty_pid
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.kitty_read import KittyRead, TabRead
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.nudge import LISTENING_VAR, RowReceiver
from kitty_workspaces.repo_files import OsRepoFiles
from kitty_workspaces.repo_status import Dirty, RepoStatus
from kitty_workspaces.row_codec import ROWS_DID_NOT_FIT, decode_rows
from kitty_workspaces.sidebar_push import (
    ROW_MAX_WAIT_S,
    ROW_QUIET_S,
    RowBurst,
    RowPasses,
    SidebarReader,
    SidebarRows,
    os_window_rows,
)
from kitty_workspaces.sidebar_view import AGENT_GLYPHS, render
from kitty_workspaces.snapshot_fakes import (
    FakeChild,
    FakeGroup,
    FakeKittyBoss,
    FakeKittyWindow,
    FakeMainLoop,
    FakeSpawner,
    WindowRef,
    dock_sidebar,
    kitty_boss,
    kitty_tab,
    no_repos,
)
from kitty_workspaces.transports import BossTransport
from kitty_workspaces.workspace_repos import REPO_TOUCHED_VAR, WorkspaceRepos
from kitty_workspaces_agents import AgentState, AgentTable
from kitty_workspaces_recipes import RecipeNames
from kitty_workspaces_reports import WindowReportStore
from program_status_probe import ProgramStatusRecord
from program_status_probe import program_status_record as record
from repo_fixtures import git, new_repo, short_commit, stop_session, temp_dir, wait_for_ssh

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
        self.agents = AgentTable()
        self.rows = SidebarRows(UID, self.kitty_pid, RecipeNames(), no_repos(), self.agents)  # never listed: no Ad-hoc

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
        self.rows.push(KittyObjectReader(two_os_windows()).read().sidebar_tabs(), 0.0)
        self.assertEqual(self.pushed(), SECOND_ROWS)

    def test_pushes_nothing_without_a_sidebar(self) -> None:
        self.rows.push(None, 0.0)
        self.assertIsNone(self.pushed())

    def test_without_a_listening_sidebar_a_push_is_silent(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            SidebarRows(UID, unused_kitty_pid() + 1, RecipeNames(), no_repos(), AgentTable()).push((), 0.0)
        self.assertEqual(stderr.getvalue(), "")

    def test_a_failed_send_is_printed_not_raised(self) -> None:
        stderr = io.StringIO()
        failure = OSError(24, "Too many open files")
        with mock.patch("kitty_workspaces.sidebar_push.send_rows", side_effect=failure), redirect_stderr(stderr):
            self.rows.push((), 0.0)
        self.assertIn("Too many open files", stderr.getvalue())

    def test_rows_that_do_not_fit_say_so_on_every_row_step(self) -> None:
        boss = kitty_boss([kitty_tab(n, f"w{n}", n) for n in range(1, 66)])
        manager = boss.os_window_map[1]
        dock_sidebar(manager, 999)
        reader = KittyObjectReader(boss)
        self.rows.push(reader.sidebar_tabs(), 0.0)
        self.assertEqual(self.receiver.drain(), ROWS_DID_NOT_FIT)
        manager.tabs.append(kitty_tab(66, "w66", 66))
        self.rows.push(reader.sidebar_tabs(), 0.0)
        self.assertEqual(self.receiver.drain(), ROWS_DID_NOT_FIT, "the Sidebar reads kitty again on each one")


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


def marked(gamma: AgentMark | None = None, delta: AgentMark | None = None) -> tuple[WorkspaceRow, ...]:
    """SECOND_ROWS, the rows of the Sidebar's OS window of two_os_windows, with these agent marks."""
    return (replace(SECOND_ROWS[0], agent=gamma), replace(SECOND_ROWS[1], agent=delta))


BLOCKED_1: Final = AgentMark(AgentState.BLOCKED, 1)
DONE_1: Final = AgentMark(AgentState.DONE, 1)
MARK_CASES: Final[dict[str, tuple[str, str, AgentMark | None]]] = {
    "blocked over done": ("done", "blocked", BLOCKED_1),
    "blocked over error": ("blocked", "error", BLOCKED_1),
    "error over done": ("error", "done", AgentMark(AgentState.ERROR, 1)),
    "done over working": ("working", "done", DONE_1),
    "working over idle": ("idle", "working", AgentMark(AgentState.WORKING, 1)),
    "two done": ("done", "done", AgentMark(AgentState.DONE, 2)),
    "only idle": ("idle", "idle", None),
}
"""Two windows of one Workspace each holding one record in these states, and the agent mark its row shows."""


class AgentMarkTest(PushTestCase):
    """two_os_windows through the watcher: kitty tells it a window's records, then marks the tab bar dirty.

    In the Sidebar's OS window, gamma (active) holds windows 6 and 8, delta window 7; OS window 1 holds windows 1-5.
    """

    def setUp(self) -> None:
        super().setUp()
        self.loop = FakeMainLoop()
        self.boss = two_os_windows()
        self.use_reader(KittyObjectReader(self.boss))
        self.enterContext(mock.patch.object(watcher, "_main_kitty", None))
        self.enterContext(mock.patch.object(watcher, "PROCESS_AGENTS", self.agents))

    def use_reader(self, reader: SidebarReader, fallback: SidebarReader | None = None) -> None:
        """Run the row step through `reader`, then `fallback` (default: `reader`) once kitty's internals moved."""
        passes = RowPasses(reader, lambda: fallback or reader, self.rows, self.loop.arm, self.loop.clock)
        self.enterContext(mock.patch.object(watcher, "_row_passes", passes))

    def told(self, window_id: int, *records: ProgramStatusRecord) -> tuple[WorkspaceRow, ...] | None:
        """kitty's events for window `window_id` now holding `records`; the rows pushed a burst later, None for none."""
        watcher.on_program_status_change(self.boss, WindowRef(window_id), {"program_status": list(records)})
        watcher.on_tab_bar_dirty(self.boss, WindowRef(window_id), {"tab_manager": object()})
        self.loop.advance(1.0)
        return self.pushed()

    def shown(self, window_id: int, *records: ProgramStatusRecord) -> tuple[WorkspaceRow, ...] | None:
        """`told`, to a Sidebar that just started listening: the rows are pushed even when they repeat the last."""
        self.rows.sidebar_listening()
        return self.told(window_id, *records)

    def test_a_blocked_window_of_a_workspace_i_am_not_in_marks_its_row_within_the_burst(self) -> None:
        watcher.on_program_status_change(self.boss, WindowRef(7), {"program_status": [record("blocked")]})
        watcher.on_tab_bar_dirty(self.boss, WindowRef(7), {"tab_manager": object()})
        self.assertIsNone(self.pushed())
        self.loop.advance(ROW_MAX_WAIT_S)
        self.assertEqual(self.pushed(), marked(delta=BLOCKED_1))

    def test_the_mark_is_the_most_urgent_state_among_the_workspaces_windows(self) -> None:
        for name, (first, second, mark) in MARK_CASES.items():
            with self.subTest(name):
                self.told(6, record(first))
                self.assertEqual(self.shown(8, record(second)), marked(gamma=mark))

    def test_a_windows_state_is_the_most_urgent_of_its_records_sub_records_included(self) -> None:
        self.assertEqual(
            self.told(7, record("working"), record("blocked", sub_id="tool"), record("done", sub_id="tool/x")),
            marked(delta=BLOCKED_1),
        )
        self.assertEqual(
            self.told(7, record("error", sub_id="tool"), record("working")),
            marked(delta=AgentMark(AgentState.ERROR, 1)),
        )

    def test_any_reporting_program_counts_whatever_its_app(self) -> None:
        self.told(6, record("blocked", app="terraform"))
        self.assertEqual(self.told(8, record("blocked")), marked(gamma=AgentMark(AgentState.BLOCKED, 2)))
        self.assertEqual(self.told(7, record("done", app="omp")), marked(AgentMark(AgentState.BLOCKED, 2), DONE_1))

    def test_the_count_follows_a_second_agent_blocking_and_one_being_answered(self) -> None:
        glyph = AGENT_GLYPHS[AgentState.BLOCKED]
        steps = (
            (6, "blocked", BLOCKED_1, f"▸1 {'gamma':<17} {glyph} 2"),
            (8, "blocked", AgentMark(AgentState.BLOCKED, 2), f"▸1 {'gamma':<15} {glyph} 2 2"),
            (6, "working", BLOCKED_1, f"▸1 {'gamma':<17} {glyph} 2"),
        )
        for window_id, state, mark, drawn in steps:
            with self.subTest(window=window_id, state=state):
                pushed = self.told(window_id, record(state))
                self.assertEqual(pushed, marked(gamma=mark))
                self.assertEqual(render(pushed or (), width=24, height=10, selected=None).lines[1].text, drawn)

    def test_with_no_record_or_only_idle_ones_the_rows_read_as_without_agents(self) -> None:
        self.assertEqual(self.told(7, record("idle"), record("idle", sub_id="a")), SECOND_ROWS)
        self.assertEqual(self.shown(6), SECOND_ROWS)

    def test_the_mark_goes_when_kitty_drops_the_record_and_a_looked_at_blocked_keeps_it(self) -> None:
        self.assertEqual(self.told(7, record("blocked"), record("done", sub_id="x")), marked(delta=BLOCKED_1))
        # Seen: kitty drops done and error only, and tells what is left.
        self.assertEqual(self.shown(7, record("blocked")), marked(delta=BLOCKED_1), "a looked-at blocked stays")
        self.assertEqual(self.told(7), marked(), "the command ended: kitty dropped blocked")
        self.assertEqual(self.told(7, record("done")), marked(delta=DONE_1))
        self.assertEqual(self.told(7), marked(), "Seen: kitty dropped done")

    def test_a_closed_window_takes_its_mark_with_it(self) -> None:
        self.told(6, record("blocked"))
        self.assertEqual(self.shown(8, record("done")), marked(gamma=BLOCKED_1))
        self.boss.os_window_map[2].tabs.pop(0)  # window 6 was its tab's one window: delta's tab comes first now
        watcher.on_close(self.boss, WindowRef(6), {})
        watcher.on_tab_bar_dirty(self.boss, WindowRef(6), {"tab_manager": object()})
        self.loop.advance(1.0)
        delta, gamma = WorkspaceRow("delta", 1, False, 1), WorkspaceRow("gamma", 2, True, 1, agent=DONE_1)
        self.assertEqual(self.pushed(), (delta, gamma))
        self.assertNotIn(6, self.agents.held, "the Agent table holds no window kitty closed")

    def test_workspace_order_and_numbering_are_unchanged_by_agent_state(self) -> None:
        self.told(7, record("blocked"))
        pushed = self.told(6, record("working")) or ()
        self.assertEqual(
            [(row.index, row.name, row.is_active, row.tab_count) for row in pushed],
            [(row.index, row.name, row.is_active, row.tab_count) for row in SECOND_ROWS],
        )
        self.assertEqual(pushed, marked(AgentMark(AgentState.WORKING, 1), BLOCKED_1))

    def test_a_progress_report_changes_no_state_and_sends_no_row_message(self) -> None:
        self.assertEqual(self.told(7, record("working", progress=10)), marked(delta=AgentMark(AgentState.WORKING, 1)))
        self.assertIsNone(self.told(7, record("working", progress=20)))
        self.assertIsNone(self.told(7, record("working", progress=30)))

    def test_a_window_in_a_tab_dock_counts_and_the_os_windows_own_dock_does_not(self) -> None:
        delta_tab = self.boss.os_window_map[2].tabs[1]
        delta_tab.windows.tab_docks.append(FakeGroup(50, [FakeKittyWindow(50, "delta")]))
        readers: dict[str, SidebarReader] = {
            "kitty objects": KittyObjectReader(self.boss),
            "ls": LsReader(BossTransport(self.boss)),
        }
        for name, reader in readers.items():
            with self.subTest(reader=name):
                self.use_reader(reader)
                self.assertEqual(self.shown(50, record("error")), marked(delta=AgentMark(AgentState.ERROR, 1)))
                self.told(50)
                self.assertEqual(self.shown(SIDEBAR_ID, record("blocked")), marked(), "the Sidebar is in no Workspace")
                self.told(SIDEBAR_ID)

    def test_a_window_of_another_os_window_leaves_the_sidebars_rows_unmarked(self) -> None:
        self.assertEqual(self.told(2, record("blocked")), SECOND_ROWS)

    def test_rows_read_through_ls_carry_the_same_marks(self) -> None:
        stderr = io.StringIO()
        self.use_reader(KittyObjectReader(BrokenBoss(self.boss)), LsReader(BossTransport(self.boss)))
        with redirect_stderr(stderr):
            self.told(6, record("blocked"))
            pushed = self.told(7, record("done"))
        self.assertEqual(pushed, marked(BLOCKED_1, DONE_1))
        self.assertEqual(stderr.getvalue().count("internals changed"), 1)


def gamma_delta(gamma: RepoStatus | None, delta: RepoStatus | None = None) -> tuple[WorkspaceRow, ...]:
    """SECOND_ROWS, the rows of the Sidebar's OS window of two_os_windows, with these Repo statuses."""
    return (replace(SECOND_ROWS[0], repo=gamma), replace(SECOND_ROWS[1], repo=delta))


def command_finished(window: kitty_objects.KittyWindowRef) -> None:
    """kitty's event, through the watcher, for a command that finished in `window`."""
    watcher.on_cmd_startstop(object(), window, {"is_start": False, "cmdline": "", "exit_status": 0})


def saved_in(directory: Path | str | None) -> None:
    """kitty's event, through the watcher, for nvim's save hook naming `directory` from delta's window.

    Delta's window is in no repository: what counts is the directory. None is the clearing event.
    """
    value = None if directory is None else str(directory)
    watcher.on_set_user_var(object(), WindowRef(7), {"key": REPO_TOUCHED_VAR, "value": value})


def cwd_reported(window: kitty_objects.KittyWindowRef, directory: Path) -> None:
    """kitty's event, through the watcher, for `window` reporting `directory` as its working directory."""
    watcher.on_cwd_change(object(), window, {"cwd": str(directory), "host": ""})


SSH: Final = "exec -a ssh sleep 60"
"""A process named ssh (bash's `exec -a`)."""
SSH_IN_THE_FOREGROUND_GROUP: Final[dict[str, list[str]]] = {
    "ssh in the foreground": ["bash", "-c", SSH],
    "ssh started by the foreground process": ["sh", "-c", f"bash -c '{SSH}'; true"],
    "ssh two levels below it": ["sh", "-c", f"sh -c \"bash -c '{SSH}'; true\"; true"],
    "ssh forked by another of its threads": [
        sys.executable,
        "-c",
        "import subprocess, threading, time\n"
        f"threading.Thread(target=lambda: (subprocess.Popen(['bash', '-c', '{SSH}']), time.sleep(60))).start()\n"
        "time.sleep(60)",
    ],
}
SSH_IN_ANOTHER_GROUP: Final = ["sh", "-c", f"setsid bash -c '{SSH}' & sleep 60"]
SSH_IN_A_PIPELINE: Final[dict[str, str]] = {
    "ssh after a running first command": f"sleep 60 | bash -c '{SSH}'",
    "ssh below a later member": f"sleep 60 | sh -c \"bash -c '{SSH}'; true\"",
    "in a nested job-control shell": f"bash -c \"set -m; sleep 60 | bash -c '{SSH}'\"",
}
"""Foreground jobs of a job-control shell with ssh beside the group's leader, not below it."""
SSH_IN_ANOTHER_JOB: Final = f"bash -c '{SSH}' & sleep 60 | cat"
"""A foreground job without ssh, while the same shell runs ssh in a background job."""


def ssh_session(case: unittest.TestCase, argv: list[str], cwd: Path) -> subprocess.Popen[bytes]:
    """`argv` in `cwd`, in a session of its own, killed with everything below it after `case`.

    Returns once a process named ssh runs below it.
    """
    process = subprocess.Popen(argv, cwd=cwd, start_new_session=True, stdin=subprocess.PIPE)
    case.addCleanup(stop_session, process)
    wait_for_ssh(process.pid)
    return process


def job_on_a_terminal(case: unittest.TestCase, command: str, cwd: Path) -> tuple[int, int]:
    """`command` run in `cwd` by a job-control shell on a terminal of its own: (the terminal's fd, the shell's pid).

    Returns once a process named ssh runs below the shell and the shell has
    handed the terminal to a job. The shell and everything below it are
    killed after `case`, then the terminal is closed.
    """
    master, slave = os.openpty()
    case.addCleanup(os.close, master)
    # Not a group leader, so `setsid` keeps its pid, then takes the terminal as its controlling one.
    process = subprocess.Popen(
        ["setsid", "-c", "bash", "-c", f"set -m; {command}"], cwd=cwd, stdin=slave, stdout=slave, stderr=slave
    )
    os.close(slave)
    case.addCleanup(stop_session, process)
    wait_for_ssh(process.pid)
    deadline = time.monotonic() + 5.0
    while _foreground_group_of(master) in (0, process.pid):
        if time.monotonic() > deadline:
            raise AssertionError("the shell never handed the terminal to a job")
        time.sleep(0.01)
    return master, process.pid


def _foreground_group_of(terminal: int) -> int:
    """The foreground process group of `terminal`; 0 while it has none."""
    try:
        return os.tcgetpgrp(terminal)
    except OSError:
        return 0


class RepoStatusTestCase(PushTestCase):
    """two_os_windows, each window of the Sidebar's OS window reporting a directory in no repository; two repositories."""

    def setUp(self) -> None:
        super().setUp()
        scratch = temp_dir(self)
        self.plain = scratch / "plain"
        self.plain.mkdir()
        self.repo_a = new_repo(scratch / "a", branch="a-branch")
        self.repo_b = new_repo(scratch / "b", branch="b-branch")
        self.boss = two_os_windows()
        self.reports = WindowReportStore()
        for window_id in (6, 7, 8):
            self.report(window_id, self.plain)
        self.spawner = FakeSpawner()
        self.repos = WorkspaceRepos(self.reports, OsRepoFiles(), self.spawner)
        self.rows = SidebarRows(UID, self.kitty_pid, RecipeNames(), self.repos, self.agents)

    def window(self, window_id: int) -> FakeKittyWindow:
        """Window `window_id` of the Sidebar's OS window."""
        tabs = self.boss.os_window_map[2].tabs
        windows = (window for tab in tabs for group in tab.windows.groups for window in group.windows)
        return next(window for window in windows if window.id == window_id)

    def report(self, window_id: int, directory: Path) -> None:
        self.reports.cwd_reported(window_id, str(directory))

    def focus(self, window_id: int, at: float) -> None:
        self.window(window_id).last_focused_at = at

    def sleep_in(self, directory: Path, *, new_session: bool = False) -> int:
        """The pid of a process in `directory`, killed after the test: in the test's process group, unless `new_session`."""
        process = subprocess.Popen(["sleep", "60"], cwd=directory, start_new_session=new_session)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process.pid

    def hide_sidebar(self) -> FakeGroup:
        """Undock the Sidebar from its OS window; returns its dock, for show_sidebar."""
        return self.boss.os_window_map[2].os_window_docks.pop()

    def show_sidebar(self, dock: FakeGroup) -> None:
        """Dock the Sidebar that hide_sidebar undocked again."""
        self.boss.os_window_map[2].os_window_docks.append(dock)


A = RepoStatus("a-branch")
B = RepoStatus("b-branch")
UNKNOWN_B = replace(B, dirty=Dirty.UNKNOWN)
ROW_PUSHED_S: Final = 0.2
"""Long enough for a burst armed now to have pushed (ROW_MAX_WAIT_S and a tick), short against the check timeout."""


class WorkspaceRepoTest(RepoStatusTestCase):
    """Which repository each row shows, read through both kitty readers."""

    def shown(self) -> dict[str, tuple[WorkspaceRow, ...]]:
        """The rows of the Sidebar's OS window as each reader's tabs give them, each with its Repo status."""
        readers = {"kitty objects": KittyObjectReader(self.boss), "ls": LsReader(BossTransport(self.boss))}
        shown: dict[str, tuple[WorkspaceRow, ...]] = {}
        for name, reader in readers.items():
            tabs: tuple[TabRead, ...] = reader.sidebar_tabs() or ()
            shown[name] = WorkspaceRepos(self.reports, OsRepoFiles(), self.spawner).shown(
                os_window_rows(tabs), tabs, 0.0
            )
        return shown

    def assertShown(self, expected: tuple[WorkspaceRow, ...]) -> None:
        for name, rows in self.shown().items():
            with self.subTest(reader=name):
                self.assertEqual(rows, expected)

    def test_a_workspace_shows_the_repo_of_its_window_focused_last(self) -> None:
        self.report(6, self.repo_a)
        self.report(8, self.repo_b / ".git" / "..")
        with self.subTest("never focused: the active tab's"):
            self.assertShown(gamma_delta(B))
        self.focus(8, 1.0)
        self.focus(6, 2.0)
        with self.subTest("the other tab focused last"):
            self.assertShown(gamma_delta(A))
        self.report(7, self.repo_a)
        with self.subTest("two Workspaces in one repository"):
            self.assertShown(gamma_delta(A, A))
        self.report(6, self.plain)
        with self.subTest("a window in no repository"):
            self.assertShown(gamma_delta(None, A))

    def test_a_window_that_never_reported_is_read_from_the_system(self) -> None:
        self.window(8).child = FakeChild(pid=self.sleep_in(self.repo_b))
        self.reports.forget(8)
        self.assertShown(gamma_delta(B))

    def test_in_a_tab_the_group_focused_last_stands_for_it_by_its_base_window(self) -> None:
        groups = self.boss.os_window_map[2].tabs[0].windows.groups  # gamma's tab of window 6
        groups[0].windows.append(FakeKittyWindow(10, "gamma"))  # an overlay over window 6
        groups.append(FakeGroup(9, [FakeKittyWindow(9, "gamma")]))  # a split
        self.report(6, self.repo_a)
        self.report(9, self.plain)
        self.report(10, self.repo_b)
        self.focus(6, 1.0)
        self.focus(9, 2.0)
        with self.subTest("the split focused last"):
            self.assertShown(gamma_delta(None))
        self.focus(10, 3.0)
        with self.subTest("the overlay focused last: its base window's"):
            self.assertShown(gamma_delta(A))

    def test_a_window_running_ssh_has_no_workspace_repo_whatever_it_reported(self) -> None:
        self.report(8, self.repo_a)
        self.assertShown(gamma_delta(A))
        for name, argv in SSH_IN_THE_FOREGROUND_GROUP.items():
            with self.subTest(name):
                self.window(8).child = FakeChild(pid=ssh_session(self, argv, self.repo_a).pid)
                self.assertShown(gamma_delta(None))

    def test_ssh_in_another_process_group_is_not_the_windows(self) -> None:
        self.report(8, self.repo_a)
        self.window(8).child = FakeChild(pid=ssh_session(self, SSH_IN_ANOTHER_GROUP, self.repo_a).pid)
        self.assertShown(gamma_delta(A))

    def test_ssh_anywhere_in_a_pipeline_has_no_workspace_repo(self) -> None:
        self.report(8, self.repo_a)
        self.assertShown(gamma_delta(A))
        for name, command in SSH_IN_A_PIPELINE.items():
            with self.subTest(name):
                terminal, shell = job_on_a_terminal(self, command, self.repo_a)
                self.window(8).child = FakeChild(child_fd=terminal, pid=shell)
                self.assertShown(gamma_delta(None))

    def test_ssh_in_another_job_of_the_same_shell_is_not_the_windows(self) -> None:
        self.report(8, self.repo_a)
        terminal, shell = job_on_a_terminal(self, SSH_IN_ANOTHER_JOB, self.repo_a)
        self.window(8).child = FakeChild(child_fd=terminal, pid=shell)
        self.assertShown(gamma_delta(A))

    def test_an_ssh_check_past_its_read_bound_counts_as_remote(self) -> None:
        self.report(8, self.repo_a)
        self.window(8).child = FakeChild(pid=self.sleep_in(self.repo_a, new_session=True))
        tabs = KittyObjectReader(self.boss).sidebar_tabs() or ()
        repos = WorkspaceRepos(self.reports, OsRepoFiles(), self.spawner)
        self.assertEqual(repos.shown(os_window_rows(tabs), tabs, 0.0), gamma_delta(A))
        with mock.patch.object(kitty_objects, "_WALK_READS", 2):
            repos = WorkspaceRepos(self.reports, OsRepoFiles(), self.spawner)
            self.assertEqual(repos.shown(os_window_rows(tabs), tabs, 0.0), gamma_delta(None))


class CountingReader:
    """A SidebarReader that counts its reads: one per row step."""

    def __init__(self, reader: SidebarReader) -> None:
        self._reader = reader
        self.reads = 0

    def sidebar_tabs(self) -> tuple[TabRead, ...] | None:
        self.reads += 1
        return self._reader.sidebar_tabs()


class PushedRepoStatusTest(RepoStatusTestCase):
    """The row step and kitty's events, through the watcher of a kitty that is not the Main kitty."""

    def setUp(self) -> None:
        super().setUp()
        self.loop = FakeMainLoop()
        reader = self.reader = CountingReader(KittyObjectReader(self.boss))
        self.passes = RowPasses(reader, lambda: reader, self.rows, self.loop.arm, self.loop.clock)
        self.report(8, self.repo_b)
        for name, value in (
            ("_main_kitty", None),
            ("_row_passes", self.passes),
            ("_reads_focus", False),
            ("PROCESS_REPORTS", self.reports),
        ):
            self.enterContext(mock.patch.object(watcher, name, value))

    def burst_pushed(self) -> tuple[WorkspaceRow, ...] | None:
        """What the burst armed so far pushes; None when nothing armed it or it pushed nothing."""
        self.loop.advance(ROW_PUSHED_S)
        return self.pushed()

    def burst_ran(self) -> bool:
        """Whether a burst armed so far ran a row step."""
        reads = self.reader.reads
        self.loop.advance(ROW_PUSHED_S)
        return self.reader.reads != reads

    def show_b_clean(self) -> None:
        """The row step and B's first dirty check, clean; the push shows B clean."""
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.loop.advance(1.0)
        self.spawner.started[-1].finish(Dirty.CLEAN)
        self.assertEqual(self.burst_pushed(), gamma_delta(replace(B, dirty=Dirty.CLEAN)))

    def advance_to(self, now: float) -> None:
        self.loop.advance(now - self.loop.clock.now)

    def test_repo_status_work_happens_only_while_kitty_shows_a_sidebar(self) -> None:
        sidebar = self.hide_sidebar()
        self.passes.run_pass()
        self.assertFalse(self.repos.showing)
        cwd_reported(WindowRef(8), self.repo_a)
        watcher.on_focus_change(object(), WindowRef(8), {"focused": True})
        command_finished(WindowRef(8))
        saved_in(self.repo_b)
        self.assertEqual(self.loop.timers, [], "an event without a Sidebar armed the row step")

        self.show_sidebar(sidebar)
        self.passes.run_pass()
        self.assertTrue(self.repos.showing)
        self.assertEqual(self.pushed(), gamma_delta(A))

        self.hide_sidebar()
        self.passes.run_pass()
        self.assertFalse(self.repos.showing)
        self.assertIsNone(self.pushed())

    def test_a_finished_command_pushes_only_when_a_repo_status_changed(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        window = self.window(8)

        watcher.on_cmd_startstop(object(), window, {"is_start": False, "cmdline": "ls", "exit_status": 0})
        self.assertFalse(self.burst_ran(), "nothing changed")

        git(self.repo_b, "switch", "-q", "-c", "other")
        watcher.on_cmd_startstop(object(), window, {"is_start": True, "cmdline": "git switch", "exit_status": 0})
        self.assertFalse(self.burst_ran(), "the command only started")
        command_finished(window)
        self.assertEqual(self.burst_pushed(), gamma_delta(RepoStatus("other")))

    def test_two_workspaces_in_one_repository_share_its_repo_status(self) -> None:
        self.report(7, self.repo_b / "sub" / "..")
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B, B))
        git(self.repo_b, "switch", "-q", "--detach")
        command_finished(self.window(8))
        detached = RepoStatus(short_commit(self.repo_b), detached=True)
        self.assertEqual(self.burst_pushed(), gamma_delta(detached, detached))

    def test_a_linked_worktree_and_its_main_checkout_are_each_their_own_repo_status(self) -> None:
        worktree = self.repo_b.parent / "b-side"
        git(self.repo_b, "worktree", "add", "-q", "-b", "side", str(worktree))
        side = RepoStatus("side", linked_worktree=True)
        self.report(7, self.repo_b)
        self.report(8, worktree)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(side, B))
        git(self.repo_b, "switch", "-q", "-c", "other")
        command_finished(self.window(7))
        self.assertEqual(self.burst_pushed(), gamma_delta(side, RepoStatus("other")))

    def test_a_repository_made_in_a_windows_directory_shows_after_its_command_finishes(self) -> None:
        self.report(8, self.plain)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(None))
        new_repo(self.plain)
        command_finished(self.window(8))
        main = RepoStatus("main")
        self.assertEqual(self.burst_pushed(), gamma_delta(main, main), "delta's window is in that directory too")

    def test_a_repository_made_where_a_row_is_shows_after_a_command_in_any_window_there(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        new_repo(self.plain)
        command_finished(self.window(6))
        self.assertEqual(self.burst_pushed(), gamma_delta(B, RepoStatus("main")), "delta's window is in that directory")

    def test_ssh_ending_shows_the_branch_line_again_even_when_another_workspace_shows_it(self) -> None:
        self.report(7, self.repo_b)
        self.window(8).child = FakeChild(pid=ssh_session(self, ["bash", "-c", SSH], self.repo_b).pid)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(None, B))
        self.window(8).child = FakeChild()  # the shell's job in the foreground again
        command_finished(self.window(8))
        self.assertEqual(self.burst_pushed(), gamma_delta(B, B))

    def test_a_window_that_reports_no_directory_leaving_its_repository_shows_none_after_its_command(self) -> None:
        self.reports.forget(8)
        self.window(8).child = FakeChild(pid=self.sleep_in(self.repo_b))
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.window(8).child = FakeChild(pid=self.sleep_in(self.plain))
        command_finished(self.window(8))
        self.assertEqual(self.burst_pushed(), gamma_delta(None))

    def test_a_directory_report_or_a_focus_change_pushes_where_the_window_now_is(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))

        cwd_reported(self.window(8), self.plain)
        self.assertEqual(self.burst_pushed(), gamma_delta(None), "cd out of the repository")

        self.report(6, self.repo_a)
        self.focus(6, 1.0)
        watcher.on_focus_change(object(), self.window(8), {"focused": False})
        self.assertEqual(self.burst_pushed(), gamma_delta(A), "focus moved to a window in another repository")

    def test_an_identical_message_is_sent_again_only_to_a_sidebar_that_starts_listening(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.passes.run_pass()
        self.assertIsNone(self.pushed())

        watcher.on_set_user_var(object(), object(), {"key": "other_var", "value": "1"})
        self.assertFalse(self.burst_ran())
        watcher.on_set_user_var(object(), object(), {"key": LISTENING_VAR, "value": "1"})
        self.assertEqual(self.burst_pushed(), gamma_delta(B))

    def test_ssh_started_in_the_same_job_is_seen_once_it_reports_a_directory(self) -> None:
        process = subprocess.Popen(
            ["bash", "-c", f"read -r line; {SSH}"], cwd=self.repo_b, start_new_session=True, stdin=subprocess.PIPE
        )
        self.addCleanup(stop_session, process)
        self.window(8).child = FakeChild(pid=process.pid)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        stdin = process.stdin
        if stdin is None:
            raise AssertionError("bash has no stdin pipe")
        stdin.write(b"go\n")
        stdin.flush()
        wait_for_ssh(process.pid)

        self.passes.run_pass()
        self.assertIsNone(self.pushed(), "the answer is kept while the window's job and directory stay")
        cwd_reported(self.window(8), self.repo_a)
        self.assertEqual(self.burst_pushed(), gamma_delta(None), "the remote shell's directory is not located")

    def test_a_recipe_save_keeps_the_last_row_steps_workspace_repos(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.report(8, self.plain)  # with no event: the burst one arms has not run yet
        self.rows.sidebar_listening()
        self.passes.recipe_saved()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(None))

    def test_when_kitty_windows_cannot_be_read_events_reread_every_shown_repo(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            for branch in ("other", "third"):
                git(self.repo_b, "switch", "-q", "-c", branch)
                command_finished(WindowRef(8))
                self.assertEqual(self.burst_pushed(), gamma_delta(RepoStatus(branch)))
        self.assertEqual(stderr.getvalue().count("internals changed"), 1)

    def test_a_finished_dirty_check_pushes_the_dirty_mark(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.assertFalse(self.burst_ran(), "the check still runs")
        (check,) = self.spawner.running()
        self.assertEqual(check.work_tree, str(self.repo_b))

        check.finish(Dirty.DIRTY)
        self.assertEqual(self.burst_pushed(), gamma_delta(replace(B, dirty=Dirty.DIRTY)))
        self.assertTrue(check.closed)
        self.assertEqual(self.loop.timers, [], "no check runs or is due: no tick")

    def test_a_check_with_the_result_shown_already_pushes_nothing(self) -> None:
        self.show_b_clean()

        command_finished(self.window(8))
        self.loop.advance(1.0)
        self.assertEqual(len(self.spawner.started), 2, "the finished command checked again")
        self.spawner.started[-1].finish(Dirty.CLEAN)
        self.assertFalse(self.burst_ran(), "the result is the one shown")

    def test_two_workspaces_in_one_repository_start_one_check(self) -> None:
        self.report(7, self.repo_b)
        self.passes.run_pass()
        self.loop.advance(1.0)
        self.assertEqual(self.spawner.work_trees(), [str(self.repo_b)])

    def test_hiding_the_sidebar_kills_its_running_checks(self) -> None:
        self.report(7, self.repo_a)
        self.passes.run_pass()
        self.loop.advance(1.0)
        self.assertEqual(len(self.spawner.running()), 2)

        self.hide_sidebar()
        self.passes.run_pass()
        self.assertEqual(self.spawner.running(), [])
        self.loop.advance(1.0)
        self.assertEqual(self.loop.timers, [], "no tick without a Sidebar")

    def test_a_file_saved_in_a_shown_workspace_repo_checks_it_again(self) -> None:
        self.show_b_clean()
        (self.repo_b / "sub").mkdir()

        saved_in(self.repo_b / "sub")
        self.loop.advance(1.0)
        self.assertEqual(self.spawner.work_trees(), [str(self.repo_b)] * 2)
        self.spawner.started[-1].finish(Dirty.DIRTY)
        self.assertEqual(self.burst_pushed(), gamma_delta(replace(B, dirty=Dirty.DIRTY)))

    def test_a_save_after_a_branch_switch_pushes_the_new_branch(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        git(self.repo_b, "switch", "-q", "-c", "other")
        saved_in(self.repo_b)
        self.assertEqual(self.burst_pushed(), gamma_delta(RepoStatus("other")))

    def test_a_git_directory_a_row_shows_touches_its_own_repository_not_the_one_it_sits_in(self) -> None:
        worktree = self.repo_b.parent / "b-side"
        git(self.repo_b, "worktree", "add", "-q", "-b", "side", str(worktree))
        self.report(7, self.repo_b)
        self.report(8, worktree)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(RepoStatus("side", linked_worktree=True), B))
        git(worktree, "switch", "-q", "-c", "side-2")
        git(self.repo_b, "switch", "-q", "-c", "other")

        saved_in(self.repo_b / ".git" / "worktrees" / "b-side")  # where git writes the worktree's commit message
        side_2 = RepoStatus("side-2", linked_worktree=True)
        self.assertEqual(self.burst_pushed(), gamma_delta(side_2, B))
        saved_in(self.repo_b / ".git")
        self.assertEqual(self.burst_pushed(), gamma_delta(side_2, RepoStatus("other")))

    def test_a_git_directory_in_no_working_tree_touches_the_row_that_shows_it(self) -> None:
        scratch = self.repo_b.parent
        bare = scratch / "bare.git"
        git(scratch, "clone", "-q", "--bare", str(self.repo_b), str(bare))
        worktree = scratch / "bare-wt"
        git(bare, "worktree", "add", "-q", "-b", "side", str(worktree))
        separate = scratch / "separate.git"
        checkout = scratch / "separate"
        git(scratch, "init", "-q", "-b", "sep", "--separate-git-dir", str(separate), str(checkout))
        git(checkout, "commit", "-q", "--allow-empty", "-m", "first")
        self.report(8, worktree)
        self.report(7, checkout)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(RepoStatus("side", linked_worktree=True), RepoStatus("sep")))
        git(worktree, "switch", "-q", "-c", "side-2")
        git(checkout, "switch", "-q", "-c", "sep-2")

        saved_in(bare / "worktrees" / "bare-wt")  # where git writes the worktree's commit message
        side_2 = RepoStatus("side-2", linked_worktree=True)
        self.assertEqual(self.burst_pushed(), gamma_delta(side_2, RepoStatus("sep")))
        saved_in(separate)
        self.assertEqual(self.burst_pushed(), gamma_delta(side_2, RepoStatus("sep-2")))

    def test_a_save_outside_every_shown_repository_and_the_clearing_event_touch_nothing(self) -> None:
        self.show_b_clean()
        git(self.repo_b, "switch", "-q", "-c", "other")  # shows if anything touches repo_b

        for directory in (self.repo_a, self.plain, "b", self.plain / "missing", f"{self.repo_b}\0", None, ""):
            with self.subTest(directory=directory):
                saved_in(directory)
                self.assertFalse(self.burst_ran())
        self.assertFalse(self.repos.touch_directory(f"{self.repo_b}\0", 1.0), "the watcher prints what raises here")
        self.assertEqual(len(self.spawner.started), 1, "a check started")

    def test_a_check_past_2_seconds_pushes_unknown_and_its_repository_rests_30_seconds(self) -> None:
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(B))
        self.advance_to(1.9)
        (check,) = self.spawner.running()
        self.assertIsNone(self.pushed(), "no `?` before the limit")
        self.assertFalse(check.closed)

        self.advance_to(2.2)
        self.assertEqual(self.pushed(), gamma_delta(UNKNOWN_B))
        self.assertTrue(check.closed, "killed")
        self.assertEqual(self.loop.timers, [], "nothing runs or is due: no tick")

        for now in (2.5, 20.0, 31.5):
            self.advance_to(now)
            command_finished(self.window(8))
            self.assertEqual(self.loop.timers, [], f"a finished command at {now} s arms nothing")
        self.assertEqual(len(self.spawner.started), 1)

        self.assertEqual(
            self.checks_after_the_rest(), [str(self.repo_b)] * 2, "the first command after the rest checks"
        )

    def timed_out(self) -> None:
        """gamma's repository B checked at 0 s and timed out by 2.2 s: it rests until about 32 s."""
        self.passes.run_pass()
        self.advance_to(2.2)
        self.assertEqual(self.pushed(), gamma_delta(UNKNOWN_B))

    def checks_after_the_rest(self) -> list[str]:
        """The work trees checked so far, once a command finished at 33 s, after B's rest."""
        self.advance_to(33.0)
        command_finished(self.window(8))
        self.loop.advance(ROW_PUSHED_S)
        return self.spawner.work_trees()

    def assertRestsUnknown(self, pushed: tuple[WorkspaceRow, ...] | None) -> None:
        """`pushed` shows B's `?` at once, B checked only before its rest, and no check is due."""
        self.assertEqual(pushed, gamma_delta(UNKNOWN_B), "`?` at once")
        self.assertEqual(self.spawner.work_trees(), [str(self.repo_b)])
        self.assertEqual(self.loop.timers, [], "no check due")

    def test_a_resting_repository_rests_on_when_its_rows_leave_it_and_come_back(self) -> None:
        self.timed_out()
        self.advance_to(5.0)
        cwd_reported(self.window(8), self.plain)
        self.assertEqual(self.burst_pushed(), gamma_delta(None), "cd out of the repository")
        self.advance_to(10.0)
        cwd_reported(self.window(8), self.repo_b)
        self.assertRestsUnknown(self.burst_pushed())

        self.report(6, self.repo_a)
        self.focus(6, 11.0)
        watcher.on_focus_change(object(), self.window(8), {"focused": False})
        self.assertEqual(self.burst_pushed(), gamma_delta(A), "focus on gamma's window in another repository")
        self.focus(8, 12.0)
        watcher.on_focus_change(object(), self.window(6), {"focused": False})
        self.assertEqual(self.burst_pushed(), gamma_delta(UNKNOWN_B), "focus back on the window in the resting one")
        self.loop.advance(1.0)
        self.assertEqual(self.spawner.work_trees(), [str(self.repo_b), str(self.repo_a)])

        self.assertEqual(
            self.checks_after_the_rest(), [str(self.repo_b), str(self.repo_a), str(self.repo_b)], "after the rest"
        )

    def test_a_repository_resting_when_the_sidebar_hides_rests_on_when_it_shows_again(self) -> None:
        self.timed_out()
        sidebar = self.hide_sidebar()
        self.advance_to(5.0)
        self.passes.run_pass()
        self.assertFalse(self.repos.showing)

        self.show_sidebar(sidebar)
        self.advance_to(10.0)
        self.passes.run_pass()
        self.assertRestsUnknown(self.pushed())

        self.assertEqual(self.checks_after_the_rest(), [str(self.repo_b)] * 2, "the first command after the rest")

    def test_a_repository_left_while_it_rests_rests_on_across_hiding_and_showing_the_sidebar(self) -> None:
        self.timed_out()
        self.advance_to(5.0)
        cwd_reported(self.window(8), self.plain)
        self.assertEqual(self.burst_pushed(), gamma_delta(None), "cd out of the repository")
        sidebar = self.hide_sidebar()
        self.advance_to(6.0)
        self.passes.run_pass()
        self.assertFalse(self.repos.showing)
        self.show_sidebar(sidebar)
        self.advance_to(8.0)
        self.passes.run_pass()
        self.assertEqual(self.pushed(), gamma_delta(None))

        self.advance_to(10.0)
        cwd_reported(self.window(8), self.repo_b)
        self.assertRestsUnknown(self.burst_pushed())

        self.assertEqual(self.checks_after_the_rest(), [str(self.repo_b)] * 2, "the first command after the rest")

    def test_a_save_in_a_resting_repository_checks_it_only_after_the_rest(self) -> None:
        self.timed_out()
        self.advance_to(10.0)
        saved_in(self.repo_b)
        self.assertFalse(self.burst_ran(), "a save in the rest changes nothing")
        self.assertEqual(self.spawner.work_trees(), [str(self.repo_b)])
        self.assertEqual(self.loop.timers, [], "no check due")

        self.advance_to(33.0)
        saved_in(self.repo_b)
        self.loop.advance(ROW_PUSHED_S)
        self.assertEqual(self.spawner.work_trees(), [str(self.repo_b)] * 2, "the first save after the rest checks")


if __name__ == "__main__":
    unittest.main()

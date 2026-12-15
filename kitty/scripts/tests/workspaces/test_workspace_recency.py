"""Workspace recency: which switches count, the change tracker's pass, `g 0` (`last`) against the fakes, and kitty's focus events."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

import kitty_workspaces_watcher as watcher
from kitty_remote.fake_tree import os_window, tab, window
from kitty_workspaces import kitten_app
from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.change_tracker import BURST_S, ChangeTracker
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.domain import OpenWorkspaces
from kitty_workspaces.fakes import FakeRecipes, FakeTabBar, FakeWorkspaces, boss_with_dock, snapshot
from kitty_workspaces.kitten_command import LAST
from kitty_workspaces.kitty_objects import KittyObjectReader, focused_workspace
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.snapshot_fakes import FakeKittyBoss, FakeKittyTab, FakeMainLoop, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import SnapshotFiles
from kitty_workspaces.snapshot_index import (
    FORMAT_VERSION,
    OSWindowGroup,
    SnapshotIndex,
    SnapshotIndexError,
    index_text,
    parse_index,
)
from kitty_workspaces.snapshot_pass import SnapshotKeeper
from kitty_workspaces.transports import BossTransport
from kitty_workspaces_recency import RecencyEntry, WorkspaceRecency
from test_adapter import FakeTransport


@dataclass
class FocusedWindow:
    """A kitty Window as `on_focus_change` passes it: only its tab matters."""

    tab: FakeKittyTab | None

    def tabref(self) -> FakeKittyTab | None:
        return self.tab


class BrokenWindow:
    """A kitty Window from a kitty whose internals moved: it has no tab reference."""


def switches(*names: str | None) -> WorkspaceRecency:
    recency = WorkspaceRecency()
    for name in names:
        recency.activated(name)
    return recency


class WorkspaceRecencyTest(unittest.TestCase):
    def test_only_a_change_of_workspace_counts(self) -> None:
        recency = WorkspaceRecency()

        recorded = [recency.activated(name) for name in ("alpha", "alpha", None, "alpha", "beta", None, "alpha")]

        self.assertEqual(recorded, [True, False, False, False, True, False, True])
        self.assertEqual(dict(recency.entries()), {"beta": RecencyEntry(2, 1), "alpha": RecencyEntry(3, 2)})

    def test_the_counter_only_grows_and_each_workspace_counts_its_switches(self) -> None:
        recency = switches("a", "b", "a", "c", "a", "b")

        self.assertEqual(
            dict(recency.entries()), {"c": RecencyEntry(4, 1), "a": RecencyEntry(5, 3), "b": RecencyEntry(6, 2)}
        )
        self.assertEqual(list(recency.entries()), ["c", "a", "b"], "not least to most recent")

    def test_the_least_recent_workspace_is_dropped_beyond_the_capacity(self) -> None:
        recency = WorkspaceRecency(capacity=2)
        for name in ("a", "b", "a", "c"):
            recency.activated(name)

        self.assertEqual(dict(recency.entries()), {"a": RecencyEntry(3, 2), "c": RecencyEntry(4, 1)})

    def test_the_entries_follow_later_switches(self) -> None:
        recency = switches("a")
        entries = recency.entries()

        recency.activated("b")

        self.assertEqual(list(entries), ["a", "b"])

    def test_a_load_replaces_the_recency_and_makes_its_most_recent_workspace_the_current_one(self) -> None:
        recency = switches("x", "y", "z")

        recency.load({"b": RecencyEntry(7, 2), "a": RecencyEntry(9, 4), "c": RecencyEntry(2, 1)})

        self.assertEqual(list(recency.entries()), ["c", "b", "a"])
        self.assertFalse(recency.activated("a"), "the restored current Workspace counted as a switch")
        recency.activated("b")
        self.assertEqual(recency.entries()["b"], RecencyEntry(10, 3))

    def test_after_a_load_the_counter_stays_above_every_value_handed_out(self) -> None:
        recency = switches("x", "y", "z", "x", "y")

        recency.load({"a": RecencyEntry(2, 1)})
        recency.activated("b")

        self.assertEqual(recency.entries()["b"], RecencyEntry(6, 1))

    def test_a_load_keeps_the_most_recent_workspaces_up_to_the_capacity(self) -> None:
        recency = WorkspaceRecency(capacity=2)

        recency.load({"a": RecencyEntry(1, 1), "b": RecencyEntry(3, 1), "c": RecencyEntry(2, 1)})

        self.assertEqual(list(recency.entries()), ["c", "b"])

    def test_an_empty_load_leaves_no_current_workspace(self) -> None:
        recency = switches("a")

        recency.load({})

        self.assertEqual(dict(recency.entries()), {})
        self.assertTrue(recency.activated("a"))


class TrackerRecencyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.loop = FakeMainLoop()
        self.passes: list[float] = []
        self.recency = WorkspaceRecency()
        self.tracker = ChangeTracker(
            self.loop.arm, lambda: self.passes.append(self.loop.clock.now), recency=self.recency
        )

    def test_a_switch_of_workspace_is_recorded_and_saved_by_a_pass_a_burst_later(self) -> None:
        self.tracker.workspace_focused("alpha")
        self.tracker.workspace_focused("beta")

        self.loop.advance(BURST_S)

        self.assertEqual(list(self.recency.entries()), ["alpha", "beta"])
        self.assertEqual(self.passes, [BURST_S])

    def test_focus_inside_one_workspace_or_on_none_records_nothing_and_runs_no_pass(self) -> None:
        self.tracker.workspace_focused("alpha")
        self.loop.advance(BURST_S)

        for name in ("alpha", None, "alpha"):
            self.tracker.workspace_focused(name)
        self.loop.advance(10 * BURST_S)

        self.assertEqual(self.passes, [BURST_S])
        self.assertEqual(self.recency.entries()["alpha"], RecencyEntry(1, 1))

    def test_after_a_confirmed_quit_a_switch_is_still_recorded_but_runs_no_pass(self) -> None:
        self.tracker.quit_confirmed()

        self.tracker.workspace_focused("alpha")
        self.loop.advance(10 * BURST_S)

        self.assertEqual(self.passes, [0.0])
        self.assertIn("alpha", self.recency.entries())

    def test_without_a_recency_the_tracker_keeps_its_own(self) -> None:
        tracker = ChangeTracker(self.loop.arm, lambda: None)

        tracker.workspace_focused("alpha")

        self.assertEqual(list(tracker.recency.entries()), ["alpha"])
        self.assertEqual(dict(self.recency.entries()), {})


def last_from(workspaces: FakeWorkspaces) -> list[tuple[object, ...]]:
    """What `last` asks of kitty, run as the Workspace kitten runs it."""
    tab_bar = FakeTabBar({1: None}, [1], active=1, last_switched=None)
    kitten_app.run([LAST], workspaces, boss_with_dock(7), FakeRecipes({}, home=Path("/unused")), tab_bar)
    return workspaces.calls


class LastTest(unittest.TestCase):
    def test_goes_to_the_most_recent_workspace_other_than_the_active_one(self) -> None:
        recency = switches("a", "c", "b")
        workspaces = FakeWorkspaces({None: snapshot("a", "b", "c", active="b")}, recent=dict(recency.entries()))

        self.assertEqual(last_from(workspaces), [("switch_to", "c")])

    def test_flips_back_and_forth_between_the_two_most_recent_workspaces(self) -> None:
        recency = switches("a", "b")
        active = "b"
        visited: list[str] = []
        for _ in range(3):
            workspaces = FakeWorkspaces({None: snapshot("a", "b", "c", active=active)}, recent=dict(recency.entries()))
            last_from(workspaces)
            match workspaces.calls:
                case [("switch_to", str(name))]:
                    active = name
                case calls:
                    self.fail(f"`last` asked {calls}")
            recency.activated(active)  # kitty focuses the Workspace switched to
            visited.append(active)

        self.assertEqual(visited, ["a", "b", "a"])

    def test_skips_a_most_recent_workspace_that_has_since_closed(self) -> None:
        recency = switches("a", "c", "gone", "b")
        workspaces = FakeWorkspaces({None: snapshot("a", "b", "c", active="b")}, recent=dict(recency.entries()))

        self.assertEqual(last_from(workspaces), [("switch_to", "c")])

    def test_goes_to_a_workspace_open_in_another_os_window(self) -> None:
        recency = switches("d", "b")
        workspaces = FakeWorkspaces(
            {None: snapshot("a", "b", active="b"), 5: snapshot("d", active="d")}, recent=dict(recency.entries())
        )

        self.assertEqual(last_from(workspaces), [("switch_to", "d")])

    def test_on_a_tab_of_no_workspace_goes_back_to_the_most_recent_workspace(self) -> None:
        recency = switches("a", "b")
        workspaces = FakeWorkspaces({None: snapshot(None, "a", "b", active=None)}, recent=dict(recency.entries()))

        self.assertEqual(last_from(workspaces), [("switch_to", "b")])

    def test_does_nothing_when_no_other_workspace_is_open(self) -> None:
        for name, recent in (
            ("one open Workspace", switches("gone", "a")),
            ("no recency yet", WorkspaceRecency()),
            ("only the active one recorded", switches("a")),
        ):
            with self.subTest(name):
                workspaces = FakeWorkspaces({None: snapshot("a", None, active="a")}, recent=dict(recent.entries()))

                self.assertEqual(last_from(workspaces), [])

    def test_does_nothing_without_an_os_window(self) -> None:
        workspaces = FakeWorkspaces({}, recent=dict(switches("a", "b").entries()))

        self.assertEqual(last_from(workspaces), [])


class AdapterRecencyTest(unittest.TestCase):
    def test_reads_recency_and_the_workspaces_open_in_every_os_window(self) -> None:
        recency = switches("a", "b")
        transport = FakeTransport(
            [
                os_window(1, tab(1, window(1, "a", active=True), active=True), tab(2, window(2)), focused=True),
                os_window(2, tab(3, window(3, "b"), window(4, "b"), active=True)),
            ]
        )
        workspaces = KittyWorkspaces(transport, recency)

        self.assertEqual(workspaces.open_workspaces(), OpenWorkspaces(frozenset({"a", "b"}), active="a"))
        self.assertEqual(list(workspaces.recency()), ["a", "b"])


class FocusedWorkspaceTest(unittest.TestCase):
    def test_reads_the_workspace_of_the_focused_windows_tab(self) -> None:
        self.assertEqual(focused_workspace(FocusedWindow(kitty_tab(1, "alpha", 1, 2, active=1))), "alpha")
        self.assertIsNone(focused_workspace(FocusedWindow(kitty_tab(1, "", 1))))
        self.assertIsNone(focused_workspace(FocusedWindow(None)))

    def test_moved_kitty_internals_raise_kitty_internals_changed(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(KittyInternalsChanged):
            focused_workspace(BrokenWindow())


class WatcherFocusTest(unittest.TestCase):
    """A kitty that is not the Main kitty keeps recency in memory only."""

    def setUp(self) -> None:
        self.recency = WorkspaceRecency()
        for name, value in (("PROCESS_RECENCY", self.recency), ("_main_kitty", None), ("_reads_focus", True)):
            patcher = mock.patch.object(watcher, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_focused_window_records_its_workspace(self) -> None:
        watcher.on_focus_change(object(), FocusedWindow(kitty_tab(1, "alpha", 1)), {"focused": True})
        watcher.on_focus_change(object(), FocusedWindow(kitty_tab(2, "beta", 2)), {"focused": False})
        watcher.on_focus_change(object(), FocusedWindow(kitty_tab(3, "gamma", 3)), {"focused": True})

        self.assertEqual(list(self.recency.entries()), ["alpha", "gamma"])

    def test_moved_kitty_internals_stop_recency_after_one_report(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            watcher.on_focus_change(object(), BrokenWindow(), {"focused": True})
            watcher.on_focus_change(object(), BrokenWindow(), {"focused": True})
            watcher.on_focus_change(object(), FocusedWindow(kitty_tab(1, "alpha", 1)), {"focused": True})

        self.assertEqual(stderr.getvalue().count("internals changed"), 1)
        self.assertEqual(dict(self.recency.entries()), {})


class IndexRecencyTest(unittest.TestCase):
    def test_the_index_reads_back_its_recency(self) -> None:
        recency = {"alpha": RecencyEntry(7, 3), "beta proj": RecencyEntry(9, 1), "closed": RecencyEntry(2, 5)}
        index = SnapshotIndex((OSWindowGroup(("alpha", "beta proj")),), "alpha", recency=recency)

        self.assertEqual(parse_index(index_text(index)).recency, recency)

    def test_an_index_from_before_recency_reads_with_none(self) -> None:
        text = json.dumps({"version": 1, "min_version": 1, "workspaces": ["a"], "active": "a"})

        self.assertEqual(dict(parse_index(text).recency), {})

    def test_a_malformed_recency_is_refused(self) -> None:
        good: dict[str, object] = {
            "version": FORMAT_VERSION,
            "min_version": FORMAT_VERSION,
            "os_windows": [{"workspaces": ["a"], "sidebar": False}],
            "active": "a",
        }
        self.assertEqual(dict(parse_index(json.dumps(good)).recency), {})
        malformed: tuple[object, ...] = (
            [],
            {"a": [1, 2]},
            {"a": {"activated_at": 1}},
            {"a": {"activated_at": "1", "count": 1}},
        )
        for recency in malformed:
            with self.subTest(recency=recency), self.assertRaises(SnapshotIndexError):
                parse_index(json.dumps(good | {"recency": recency}))


class RecordingRestorer:
    """kitty during a restore, in one OS window: records the Workspaces it opens and switches to, in order."""

    def __init__(self) -> None:
        self.focused: list[str] = []

    def open_snapshot(self, path: Path) -> None:
        self.focused.append(path.stem)

    def move_tab(self, tab_id: int, next_to_window: int | None) -> None:
        raise AssertionError(f"one OS window moves no tab ({tab_id}, {next_to_window})")

    def dock_sidebar(self, next_to_window: int) -> None:
        raise AssertionError(f"no Sidebar was recorded ({next_to_window})")

    def switch_to(self, name: str) -> None:
        self.focused.append(name)


class KeeperRecencyTest(unittest.TestCase):
    """The Main kitty saves recency in the snapshot index and loads it back on restore."""

    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.files = SnapshotFiles(Path(state.name))
        self.loop = FakeMainLoop()

    def keeper(self, boss: FakeKittyBoss, recency: WorkspaceRecency) -> SnapshotKeeper:
        transport = BossTransport(boss)
        return SnapshotKeeper(
            KittyObjectReader(boss), lambda: LsReader(transport), self.files, self.loop.arm, recency=recency
        )

    def test_a_switch_is_saved_in_the_index_and_a_restart_goes_back_to_the_workspace_before_the_last(self) -> None:
        boss = kitty_boss([kitty_tab(1, "alpha", 1), kitty_tab(2, "beta", 2), kitty_tab(3, "gamma", 3)])
        recency = WorkspaceRecency()
        keeper = self.keeper(boss, recency)
        for name in ("alpha", "beta", "gamma", "beta", "alpha"):
            keeper.tracker.workspace_focused(name)
        self.loop.advance(BURST_S)
        index = keeper.read_index()
        assert index is not None, "the pass wrote no index"
        self.assertEqual(dict(index.recency), dict(recency.entries()))

        restarted = WorkspaceRecency()
        again = self.keeper(boss, restarted)
        kitty = RecordingRestorer()
        again.restore(kitty, index)
        # kitty delivers the restore's focus changes once its OS window shows, after the restore returned.
        self.assertEqual(kitty.focused, ["alpha", "beta", "gamma", "alpha"])
        for name in kitty.focused:
            again.tracker.workspace_focused(name)
        self.loop.advance(BURST_S)

        self.assertEqual(dict(restarted.entries()), dict(recency.entries()))
        workspaces = FakeWorkspaces({None: snapshot("alpha", "beta", "gamma", active="alpha")})
        workspaces.recent = dict(restarted.entries())
        self.assertEqual(last_from(workspaces), [("switch_to", "beta")])
        again.tracker.workspace_focused("gamma")
        self.assertEqual(list(restarted.entries())[-2:], ["alpha", "gamma"], "a switch after the restore is lost")

    def test_a_switch_inside_one_workspace_writes_no_new_index(self) -> None:
        boss = kitty_boss([kitty_tab(1, "alpha", 1, 2)])
        keeper = self.keeper(boss, WorkspaceRecency())
        keeper.tracker.workspace_focused("alpha")
        self.loop.advance(BURST_S)
        written = self.files.read_index()

        keeper.tracker.workspace_focused("alpha")
        self.loop.advance(10 * BURST_S)

        self.assertEqual(self.loop.timers, [])
        self.assertEqual(self.files.read_index(), written)


if __name__ == "__main__":
    unittest.main()

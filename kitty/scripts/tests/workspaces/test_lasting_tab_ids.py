"""Lasting tab ids: which tabs get an id and which windows are set, the snapshot lines that carry it, the ids kept.

The pass tests run the snapshot pass over fake kitty objects, whose Boss
answers kitty's `set-user-vars` as kitty does.
"""

from __future__ import annotations

import io
import itertools
import random
import shlex
import tempfile
import unittest
from collections.abc import Callable, Sequence
from contextlib import redirect_stderr
from dataclasses import dataclass, field, replace
from pathlib import Path

from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow
from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.kitty_read import KittyRead, TabRead
from kitty_workspaces.lasting_tab_ids import (
    IdWrite,
    LastingTabIds,
    ids_to_keep,
    new_lasting_tab_id,
    plan_all_ids,
    plan_ids,
)
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.snapshot_fakes import FakeKittyBoss, FakeKittyWindow, FakeMainLoop, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import INDEX_FILE, SnapshotFiles
from kitty_workspaces.snapshot_index import OSWindowGroup, SnapshotIndex, SnapshotIndexError, index_text, parse_index
from kitty_workspaces.snapshot_pass import KittyLastingTabIdSetter, KittyReader, SnapshotKeeper
from kitty_workspaces.snapshot_writer import LASTING_TAB_ID_VAR, TabCapture, WindowCapture, snapshot_text
from kitty_workspaces.transports import BossTransport

VAR = LASTING_TAB_ID_VAR


def no_capture(_reported_cwds: object) -> TabCapture:
    raise AssertionError("assigning ids never captures")


def read_tab(tab_id: int, workspace: str | None, *windows: tuple[int, str]) -> TabRead:
    """A tab of one-window groups: (window id, the Lasting tab id it carries, '' for none)."""
    return TabRead(
        tab_id=tab_id,
        workspace=workspace,
        title=None,
        layout="tall",
        groups=tuple((window_id,) for window_id, _ in windows),
        active_group=0,
        is_active=False,
        capture=no_capture,
        window_tab_ids=tuple(carried for _, carried in windows),
    )


def kitty(*os_windows: Sequence[TabRead]) -> KittyRead:
    return KittyRead(os_windows=tuple(tuple(tabs) for tabs in os_windows), active_os_window=0)


def counter_ids(prefix: str = "new") -> Callable[[], str]:
    numbers = itertools.count(1)
    return lambda: f"{prefix}{next(numbers)}"


def ids_of(read: KittyRead) -> list[tuple[str, ...]]:
    return [tab.window_tab_ids for tab in read.tabs()]


class PlanTest(unittest.TestCase):
    def test_every_workspace_tab_without_an_id_gets_a_new_one_on_each_window(self) -> None:
        read = kitty([read_tab(1, "alpha", (1, ""), (2, "")), read_tab(2, "beta", (3, ""))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(plan.writes, (IdWrite("new1", (1, 2)), IdWrite("new2", (3,))))
        self.assertEqual(ids_of(plan.read), [("new1", "new1"), ("new2",)])
        self.assertEqual([tab.lasting_tab_id for tab in plan.read.tabs()], ["new1", "new2"])

    def test_a_tab_of_no_workspace_gets_none(self) -> None:
        read = kitty([read_tab(1, None, (1, "")), read_tab(2, "alpha", (2, ""))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(plan.writes, (IdWrite("new1", (2,)),))
        self.assertIsNone(next(plan.read.tabs()).lasting_tab_id)

    def test_settled_tabs_need_no_write_and_the_read_is_kept_as_it_is(self) -> None:
        read = kitty([read_tab(1, "alpha", (1, "a"), (2, "a"))], [read_tab(2, "beta", (3, "b"))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(plan.writes, ())
        self.assertIs(plan.read, read)

    def test_a_window_joining_a_tab_gets_the_tab_id_and_nothing_else_is_set(self) -> None:
        read = kitty([read_tab(1, "alpha", (1, "a"), (4, ""))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(plan.writes, (IdWrite("a", (4,)),))
        self.assertEqual(ids_of(plan.read), [("a", "a")])

    def test_a_window_moved_in_takes_its_new_tab_id_and_never_the_tab_over(self) -> None:
        read = kitty([read_tab(1, "alpha", (5, "a"), (3, "b")), read_tab(2, "alpha", (6, "c"), (7, "b"), (8, "c"))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(plan.writes, (IdWrite("a", (3,)), IdWrite("c", (7,))))

    def test_a_contested_id_stays_with_the_tab_most_of_whose_windows_carry_it(self) -> None:
        # A window detached from tab 2 into a tab of its own, placed before it.
        read = kitty([read_tab(1, "alpha", (3, "a")), read_tab(2, "alpha", (1, "a"), (2, "a"))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(plan.writes, (IdWrite("new1", (3,)),))
        self.assertEqual(ids_of(plan.read), [("new1",), ("a", "a")])

    def test_on_a_tie_the_earlier_tab_keeps_a_contested_id(self) -> None:
        read = kitty([read_tab(1, "alpha", (1, "a"))], [read_tab(2, "beta", (2, "a"))])

        plan = plan_ids(read, counter_ids())

        self.assertEqual(ids_of(plan.read), [("a",), ("new1",)])

    def test_a_new_id_never_repeats_one_a_tab_carries(self) -> None:
        taken = iter(("a", "", "a", "fresh"))
        read = kitty([read_tab(1, "alpha", (1, "a")), read_tab(2, "alpha", (2, ""))])

        plan = plan_ids(read, lambda: next(taken))

        self.assertEqual(ids_of(plan.read), [("a",), ("fresh",)])

    def test_random_ids_differ_and_read_plainly_in_a_session_line_and_a_match(self) -> None:
        ids = {new_lasting_tab_id() for _ in range(100)}

        self.assertEqual(len(ids), 100)
        self.assertTrue(all(len(lasting_tab_id) == 16 and lasting_tab_id.isalnum() for lasting_tab_id in ids))


class DifferentialTest(unittest.TestCase):
    SEED = 20261206

    def random_read(self, rng: random.Random) -> KittyRead:
        """Up to 3 OS windows of up to 5 tabs of 1-3 windows, each carrying one of few ids, none, or (mostly) its tab's."""
        window_ids = itertools.count(1)
        os_windows: list[list[TabRead]] = []
        for os_window_index in range(rng.randint(1, 3)):
            tabs: list[TabRead] = []
            for tab_index in range(rng.randint(0, 5)):
                own = f"t{os_window_index}{tab_index}"
                windows = [
                    (next(window_ids), rng.choice((own, own, own, "", "a", "b"))) for _ in range(rng.randint(1, 3))
                ]
                workspace = rng.choice((None, "alpha", "beta"))
                tabs.append(read_tab(len(tabs) + 1, workspace, *windows))
            os_windows.append(tabs)
        return kitty(*os_windows)

    def test_the_fast_path_plans_what_the_full_plan_does(self) -> None:
        rng = random.Random(self.SEED)
        settled = 0
        for case in range(2000):
            read = self.random_read(rng)
            with self.subTest(seed=self.SEED, case=case):
                fast, full = plan_ids(read, counter_ids()), plan_all_ids(read, counter_ids())
                self.assertEqual((fast.read, fast.writes), (full.read, full.writes))
                self.assertEqual(plan_ids(full.read, counter_ids()).writes, (), "a planned read is not settled")
                settled += not full.writes
        self.assertGreater(settled, 100, "too few settled reads to exercise the fast path")


@dataclass
class RecordingSetter:
    calls: list[tuple[tuple[int, ...], str]] = field(default_factory=list[tuple[tuple[int, ...], str]])

    def set_lasting_tab_id(self, window_ids: Sequence[int], lasting_tab_id: str) -> None:
        self.calls.append((tuple(window_ids), lasting_tab_id))


class AssignTest(unittest.TestCase):
    def test_assigning_sets_each_write_in_kitty_and_returns_the_settled_read(self) -> None:
        setter = RecordingSetter()
        read = kitty([read_tab(1, "alpha", (1, "a"), (2, "")), read_tab(2, "beta", (3, ""))])

        settled = LastingTabIds(setter, counter_ids()).assign(read)

        self.assertEqual(setter.calls, [((2,), "a"), ((3,), "new1")])
        self.assertEqual(ids_of(settled), [("a", "a"), ("new1",)])

    def test_the_kitty_setter_sends_one_set_user_vars_per_tab(self) -> None:
        boss = kitty_boss([kitty_tab(1, "alpha", 1, 2)])

        KittyLastingTabIdSetter(boss).set_lasting_tab_id((1, 2), "a")

        self.assertEqual(boss.actions, [("set-user-vars", "--match=id:1 or id:2", f"{VAR}=a")])


def capture(lasting_tab_id: str | None, *cwds: str) -> TabCapture:
    return TabCapture(
        title=None,
        layout="tall",
        enabled_layouts=("tall",),
        layout_state="{}",
        windows=tuple(WindowCapture(window_id, cwd) for window_id, cwd in enumerate(cwds, start=1)),
        active_window=0,
        last_focused_at=0.0,
        lasting_tab_id=lasting_tab_id,
    )


def launch_vars(text: str) -> list[list[str]]:
    """The `--var` options of every launch line, split as kitty splits it."""
    return [
        [arg for arg in shlex.split(line) if arg.startswith("--var")]
        for line in text.splitlines()
        if line.startswith("launch")
    ]


class WriterTest(unittest.TestCase):
    def test_each_window_launch_line_carries_its_tab_id(self) -> None:
        text = snapshot_text([capture("a", "/x", "/y"), capture("b", "/z")])

        self.assertEqual(launch_vars(text), [[f"--var={VAR}=a"], [f"--var={VAR}=a"], [f"--var={VAR}=b"]])

    def test_a_tab_without_an_id_writes_no_var(self) -> None:
        self.assertEqual(launch_vars(snapshot_text([capture(None, "/x")])), [[]])

    def test_an_id_holding_a_dollar_comes_back_whole_after_kitty_expands_it(self) -> None:
        (line,) = (line for line in snapshot_text([capture("a$b c", "/x")]).splitlines() if line.startswith("launch"))

        self.assertIn(f"--var={VAR}=a$$b c", shlex.split(line))


class PassTestCase(unittest.TestCase):
    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)

    def keeper(self, boss: FakeKittyBoss, *, assign: bool = True, reader: KittyReader | None = None) -> SnapshotKeeper:
        return SnapshotKeeper(
            KittyObjectReader(boss) if reader is None else reader,
            lambda: LsReader(BossTransport(boss)),
            SnapshotFiles(self.directory),
            FakeMainLoop().arm,
            LastingTabIds(KittyLastingTabIdSetter(boss), counter_ids()) if assign else None,
        )

    def snapshot(self, name: str) -> str:
        return (self.directory / f"{name}.kitty-session").read_text()


def windows_of(boss: FakeKittyBoss) -> dict[int, FakeKittyWindow]:
    return {
        window.id: window
        for tab_manager in boss.os_window_map.values()
        for tab in tab_manager.tabs
        for group in tab.windows.groups
        for window in group.windows
    }


def carried(boss: FakeKittyBoss) -> dict[int, str | None]:
    return {window_id: window.user_vars.get(VAR) for window_id, window in windows_of(boss).items()}


def set_user_vars_calls(boss: FakeKittyBoss) -> list[tuple[str, ...]]:
    return [action for action in boss.actions if action[0] == "set-user-vars"]


def workspaces_boss() -> FakeKittyBoss:
    """kitty acting on a tab of no Workspace, then alpha (two tabs, the second split) and beta."""
    return kitty_boss(
        [kitty_tab(1, "", 1), kitty_tab(2, "alpha", 2), kitty_tab(3, "beta", 3), kitty_tab(4, "alpha", 4, 5)]
    )


class PassTest(PassTestCase):
    def test_one_pass_gives_every_workspace_tab_an_id_and_writes_it_into_its_snapshot(self) -> None:
        boss = workspaces_boss()

        self.keeper(boss).run_pass()

        self.assertEqual(carried(boss), {1: None, 2: "new1", 3: "new2", 4: "new3", 5: "new3"})
        self.assertEqual(launch_vars(self.snapshot("alpha")), [[f"--var={VAR}=new1"], *[[f"--var={VAR}=new3"]] * 2])
        self.assertEqual(launch_vars(self.snapshot("beta")), [[f"--var={VAR}=new2"]])

    def test_a_settled_kitty_sets_nothing_and_writes_nothing_on_the_next_pass(self) -> None:
        boss = workspaces_boss()
        keeper = self.keeper(boss)
        keeper.run_pass()
        calls = len(set_user_vars_calls(boss))
        files = {path.name: path.stat().st_mtime_ns for path in self.directory.iterdir()}

        keeper.tracker.tab_bar_changed()
        keeper.run_pass()

        self.assertEqual(len(set_user_vars_calls(boss)), calls)
        self.assertEqual({path.name: path.stat().st_mtime_ns for path in self.directory.iterdir()}, files)

    def test_a_new_tab_and_a_window_joining_a_tab_get_their_ids_at_the_next_pass(self) -> None:
        boss = workspaces_boss()
        keeper = self.keeper(boss)
        keeper.run_pass()

        tabs = boss.os_window_map[1].tabs
        tabs.append(kitty_tab(6, "beta", 6))
        tabs[1].windows.groups.append(kitty_tab(0, "alpha", 7).windows.groups[0])
        keeper.run_pass()

        self.assertEqual(carried(boss)[6], "new4")
        self.assertEqual(carried(boss)[7], "new1")
        self.assertEqual(
            set_user_vars_calls(boss)[-2:],
            [
                ("set-user-vars", "--match=id:7", f"{VAR}=new1"),
                ("set-user-vars", "--match=id:6", f"{VAR}=new4"),
            ],
        )
        self.assertEqual(launch_vars(self.snapshot("alpha"))[:2], [[f"--var={VAR}=new1"]] * 2)

    def test_a_keeper_without_id_assignment_sets_none(self) -> None:
        boss = workspaces_boss()

        self.keeper(boss, assign=False).run_pass()

        self.assertEqual(set_user_vars_calls(boss), [])
        self.assertEqual(launch_vars(self.snapshot("alpha")), [[], [], []])

    def test_the_ls_fallback_assigns_and_writes_the_same_ids(self) -> None:
        boss = workspaces_boss()
        keeper = self.keeper(boss, reader=BrokenReader())

        with redirect_stderr(io.StringIO()):
            keeper.run_pass()
            calls = len(set_user_vars_calls(boss))
            keeper.tracker.tab_bar_changed()
            keeper.run_pass()

        self.assertEqual(carried(boss), {1: None, 2: "new1", 3: "new2", 4: "new3", 5: "new3"})
        self.assertEqual(launch_vars(self.snapshot("alpha")), [[f"--var={VAR}=new1"], *[[f"--var={VAR}=new3"]] * 2])
        self.assertEqual(len(set_user_vars_calls(boss)), calls, "the second pass through `ls` set ids again")


class IndexTest(PassTestCase):
    def test_the_index_lists_each_snapshotted_tab_id_and_drops_those_of_a_workspace_closed_on_purpose(self) -> None:
        boss = workspaces_boss()
        keeper = self.keeper(boss)
        keeper.run_pass()

        self.assertEqual(self.indexed(), {"alpha": ("new1", "new3"), "beta": ("new2",)})

        del boss.os_window_map[1].tabs[2]
        keeper.run_pass()

        self.assertEqual(self.indexed(), {"alpha": ("new1", "new3")})

    def test_the_index_round_trips_ids(self) -> None:
        self.keeper(workspaces_boss()).run_pass()
        index = replace(self.index(), lasting_tab_ids={"alpha": ("x", "y $z"), "beta": ()})

        self.assertEqual(parse_index(index_text(index)), index)

    def index(self) -> SnapshotIndex:
        return parse_index((self.directory / INDEX_FILE).read_text())

    def indexed(self) -> dict[str, tuple[str, ...]]:
        return dict(self.index().lasting_tab_ids)


class BrokenReader:
    """A kitty object reader on a kitty whose internals moved."""

    def read(self) -> KittyRead:
        raise KittyInternalsChanged("moved")


def ls_tree(*user_vars: dict[str, str]) -> list[OSWindow]:
    """One OS window with one alpha tab of one window per entry, each carrying `user_vars`."""
    windows = (window(n, "alpha", user_vars=v) for n, v in enumerate(user_vars, start=1))
    return [os_window(1, tab(1, *windows, active=True), focused=True)]


@dataclass
class TreeTransport:
    tree: list[OSWindow]

    def ls(self) -> list[OSWindow]:
        return self.tree

    def action(self, name: str, *args: str) -> None:
        raise AssertionError(f"reading ids sends no action ({name} {args})")

    def close_window(self, window_id: int) -> None:
        raise AssertionError(f"reading ids closes no window ({window_id})")


class IdsToKeepTest(PassTestCase):
    def test_the_ids_to_keep_are_those_of_open_tabs_and_of_the_index(self) -> None:
        index = SnapshotIndex(
            (OSWindowGroup(("alpha", "beta")),), None, lasting_tab_ids={"alpha": ("a", "c"), "beta": ("d",)}
        )

        self.assertEqual(ids_to_keep(["a", "", "a", "b"], index), frozenset({"a", "b", "c", "d"}))
        self.assertEqual(ids_to_keep(["a", ""], None), frozenset({"a"}))

    def test_the_port_reads_the_ids_of_open_tabs_and_of_the_snapshot_index(self) -> None:
        # The index of a Main kitty whose alpha, beta and second alpha tab are new1, new2 and new3.
        self.keeper(workspaces_boss()).run_pass()
        kitty = KittyWorkspaces(TreeTransport(ls_tree({VAR: "open"}, {}, {VAR: "new1", "other": "x"})))

        self.assertEqual(kitty.lasting_tab_ids_to_keep(self.directory), {"open", "new1", "new2", "new3"})

    def test_without_an_index_the_port_keeps_the_ids_of_open_tabs(self) -> None:
        kitty = KittyWorkspaces(TreeTransport(ls_tree({VAR: "open"}, {})))

        self.assertEqual(kitty.lasting_tab_ids_to_keep(self.directory), {"open"})

    def test_an_unreadable_index_is_refused_rather_than_read_as_no_ids(self) -> None:
        (self.directory / INDEX_FILE).write_text("{")
        kitty = KittyWorkspaces(TreeTransport(ls_tree({VAR: "open"})))

        with self.assertRaises(SnapshotIndexError):
            kitty.lasting_tab_ids_to_keep(self.directory)

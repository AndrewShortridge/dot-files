"""Live Workspace snapshot tests: a private kitty killed or quit and started again on the same private dirs.

Each test runs its own private kitty (live_support: an OS window shows for a
moment). Its runtime dir (the Main kitty lock) and state dir (the snapshots)
are private too, so the user's Main kitty and snapshots are never touched.
A restart is a second kitty started on the same config, runtime and state
dirs. Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import json
import os
import signal
import statistics
import unittest
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Final, cast

from drawer_live import private_drawer
from kitty_drawer.flock_lock import try_flock
from kitty_remote.client import RemoteControlError
from kitty_remote.fake_kitty import unused_address
from kitty_remote.live_testing import QUIET_S, RC, REPO, binary, settled, type_text, wait_until
from kitty_remote.tree import OSWindow, Window
from kitty_workspaces.main_kitty import lock_path
from kitty_workspaces.ports import rows_in
from kitty_workspaces.snapshot_files import INDEX_FILE, SNAPSHOT_SUFFIX
from kitty_workspaces.snapshot_index import SnapshotIndexError, parse_index
from kitty_workspaces.snapshot_pass import BUDGET_S
from live_support import ALPHA, GAMMA, LiveWorkspaceTestCase, WorkspaceKitty, tab_sessions

FRESH: Final = "fresh"
"""An Ad-hoc Workspace: it has no recipe."""
_RESTORE_TIMEOUT_S: Final = 10.0
_MEASURE_PASSES: Final = 60
_MEASURE_KITTEN: Final = '''\
"""No-UI kitten for the live snapshot tests: times snapshot passes on kitty's main thread, one Workspace changed."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, {scripts!r})
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.snapshot_files import SnapshotFiles
from kitty_workspaces.lasting_tab_ids import LastingTabIds
from kitty_workspaces.snapshot_pass import KittyLastingTabIdSetter, SnapshotKeeper
from kitty_workspaces.transports import BossTransport


def main(args):
    pass


def timed(keeper, window_id, directory, passes):
    samples = []
    for n in range(passes):
        # A new directory for one window of the Workspace: the Workspace is rebuilt and its snapshot rewritten.
        keeper.tracker.cwd_reported(window_id, directory if n % 2 else "/")
        start = time.perf_counter_ns()
        keeper.run_pass()
        samples.append(time.perf_counter_ns() - start)
    return samples


def handle_result(args, answer, target_window_id, boss):
    name, out, passes = args[1], args[2], int(args[3])
    reader = KittyObjectReader(boss)
    read = reader.read()
    window_id = read.workspaces()[name][0].groups[0][0]
    result = {{"windows": sum(len(group) for tab in read.tabs() for group in tab.groups)}}
    for kind, make in (("objects", lambda: reader), ("ls", lambda: LsReader(BossTransport(boss)))):
        with tempfile.TemporaryDirectory() as directory:
            # The Main kitty's keeper assigns Lasting tab ids too: each measured pass checks every tab's.
            tab_ids = LastingTabIds(KittyLastingTabIdSetter(boss))
            files = SnapshotFiles(Path(directory))
            keeper = SnapshotKeeper(make(), make, files, lambda _delay, _fire: None, lasting_tab_ids=tab_ids)
            keeper.run_pass()
            result[kind] = timed(keeper, window_id, directory, passes if kind == "objects" else 10)
    with open(out + ".new", "w") as file:
        json.dump(result, file)
    os.replace(out + ".new", out)


handle_result.no_ui = True
'''


def snapshots_dir(kitty: WorkspaceKitty) -> Path:
    """Where the private kitty keeps its Workspace snapshots: its private XDG_STATE_HOME (live_testing)."""
    return kitty.config_dir / "state" / "kitty-workspaces" / "snapshots"


def main_lock(kitty: WorkspaceKitty) -> Path:
    """The Main kitty lock of kitties on this private runtime dir."""
    return lock_path(kitty.config_dir / "runtime", os.getuid())


def lock_is_free(kitty: WorkspaceKitty) -> bool:
    with try_flock(main_lock(kitty)) as taken:
        return taken


def state_files(kitty: WorkspaceKitty) -> dict[str, int]:
    """Every file in the snapshot dir with its modification time in ns."""
    directory = snapshots_dir(kitty)
    if not directory.is_dir():
        return {}
    return {path.name: path.stat().st_mtime_ns for path in directory.iterdir()}


def index(kitty: WorkspaceKitty) -> Mapping[str, object] | None:
    try:
        return cast("Mapping[str, object]", json.loads((snapshots_dir(kitty) / INDEX_FILE).read_text()))
    except (FileNotFoundError, ValueError):
        return None


def kitty_pid(kitty: WorkspaceKitty) -> int:
    """The pid of the kitty listening on `kitty.address`, found by its command line."""
    for entry in Path("/proc").iterdir():
        with suppress(OSError):
            argv = (entry / "cmdline").read_bytes().split(b"\0")
            if entry.name.isdigit() and kitty.address.encode() in argv and Path(argv[0].decode()).name == "kitty":
                return int(entry.name)
    raise AssertionError(f"no kitty process listens on {kitty.address}")


def kill_hard(kitty: WorkspaceKitty) -> None:
    """`kill -9` the kitty, and wait until it is gone."""
    os.kill(kitty_pid(kitty), signal.SIGKILL)
    if not wait_until(lambda: not RC.is_listening(kitty.address)):
        raise AssertionError("the killed kitty still listens")


@contextmanager
def started_again(kitty: WorkspaceKitty, *args: str, log_name: str = "kitty-again.log") -> Generator[WorkspaceKitty]:
    """A new kitty on `kitty`'s config, runtime and state dirs, started with `args`; stopped on exit."""
    address = unused_address()
    argv = [binary("kitty"), "--listen-on", address, *args]
    with WorkspaceKitty.running(argv, address, kitty.config_dir, log_name) as again:
        yield again


def workspace_names(kitty: WorkspaceKitty) -> list[str]:
    return [row.name for row in rows_in(kitty.workspaces, None)]


def window_cwd(window: Window) -> str:
    """The window's shell's directory; `ls` sends it, the tree's Window type leaves it out."""
    return cast("str", cast("Mapping[str, object]", window)["cwd"])


def foreground_commands(window: Window) -> list[list[str]]:
    processes = cast("list[Mapping[str, object]]", cast("Mapping[str, object]", window)["foreground_processes"])
    return [cast("list[str]", process["cmdline"]) for process in processes]


def workspace_tabs(tree: Sequence[OSWindow], name: str) -> list[tuple[str, list[str]]]:
    """Workspace `name`'s tabs in order: each tab's layout and its windows' directories."""
    return [
        (cast("str", cast("Mapping[str, object]", tab)["layout"]), [window_cwd(window) for window in tab["windows"]])
        for os_window in tree
        for tab in os_window["tabs"]
        if tab_sessions(tab) == {name}
    ]


class SnapshotTestCase(LiveWorkspaceTestCase):
    def wait_for_index(self, kitty: WorkspaceKitty, workspaces: list[str], active: str | None) -> None:
        """Wait until the snapshot index holds `workspaces` and `active`, then until no file changes any more."""
        expected = (tuple(workspaces), active)

        def holds() -> bool:
            try:
                found = parse_index((snapshots_dir(kitty) / INDEX_FILE).read_text())
            except (FileNotFoundError, SnapshotIndexError):
                return False
            return (found.workspaces, found.active) == expected

        self.assertTrue(wait_until(holds), f"the snapshot index stayed {index(kitty)}, not {expected}")
        settled(lambda: state_files(kitty), QUIET_S)

    def make_dir(self, name: str) -> Path:
        directory = self.kitty.config_dir / name
        directory.mkdir()
        return directory

    def cd(self, directory: Path) -> None:
        """`cd` the active window's shell into `directory`, as the user would."""
        window = self.kitty.active_window()
        type_text(self.kitty.address, f"cd {directory}\r")
        moved = wait_until(lambda: any(w["id"] == window and window_cwd(w) == str(directory) for w in self.windows()))
        self.assertTrue(moved, f"the shell stayed out of {directory}")

    def windows(self) -> list[Window]:
        return [window for os_window in self.kitty.ls() for tab in os_window["tabs"] for window in tab["windows"]]


class RestoreTest(SnapshotTestCase):
    def test_a_killed_kitty_comes_back_with_its_workspaces_tabs_layouts_and_directories(self) -> None:
        here, there = self.make_dir("here"), self.make_dir("there")
        self.open(ALPHA)
        self.kitty.action("new_tab_with_cwd")
        self.cd(here)
        self.kitty.action("goto_layout", "splits")
        self.kitty.action("launch", "--location=vsplit", "--cwd=current")
        self.kitty.workspaces.create(FRESH, str(there))
        type_text(self.kitty.address, "sleep 1000\r")
        self.assertTrue(wait_until(lambda: ["sleep", "1000"] in foreground_commands(self.windows()[-1])))
        self.open(GAMMA)
        self.close_active_workspace()
        self.open(ALPHA)
        self.wait_for_index(self.kitty, [ALPHA, FRESH], ALPHA)
        tree = self.kitty.ls()
        before = {name: workspace_tabs(tree, name) for name in (ALPHA, FRESH)}
        self.assertEqual(before[ALPHA][2], ("splits", [str(here), str(here)]))
        self.assertFalse((snapshots_dir(self.kitty) / f"{GAMMA}{SNAPSHOT_SUFFIX}").exists(), "gamma's snapshot stayed")

        kill_hard(self.kitty)
        with started_again(self.kitty) as again:
            self.assertTrue(wait_until(lambda: workspace_names(again) == [ALPHA, FRESH], _RESTORE_TIMEOUT_S))
            tree = again.ls()

            for name in (ALPHA, FRESH):
                with self.subTest(workspace=name):
                    self.assertEqual(workspace_tabs(tree, name), before[name])
            with self.subTest("the active Workspace"):
                snapshot = again.workspaces.os_window(None)
                self.assertEqual(None if snapshot is None else snapshot.active_workspace, ALPHA)
            with self.subTest("the window that ran sleep is a shell"):
                (fresh_tab,) = (tab for tab in tree[0]["tabs"] if tab_sessions(tab) == {FRESH})
                (window,) = fresh_tab["windows"]
                self.assertEqual(window_cwd(window), str(there))
                self.assertNotIn(["sleep", "1000"], foreground_commands(window))
            self.assertLogClean(again)

    def test_a_quit_kitty_comes_back_with_a_change_made_just_before_the_quit(self) -> None:
        self.open(ALPHA)
        self.wait_for_index(self.kitty, [ALPHA], ALPHA)

        # The quit follows the new tab within the burst: only the quit's own pass can save it.
        self.kitty.action("new_tab_with_cwd")
        with suppress(RemoteControlError, OSError):
            self.kitty.action("quit")
        self.assertTrue(wait_until(lambda: not RC.is_listening(self.kitty.address)), "kitty did not quit")

        with started_again(self.kitty) as again:
            self.assertTrue(wait_until(lambda: workspace_names(again) == [ALPHA], _RESTORE_TIMEOUT_S))
            self.assertEqual(len(workspace_tabs(again.ls(), ALPHA)), 3)

    def test_a_workspace_not_open_still_opens_from_its_recipe_and_no_snapshot_lands_among_the_recipes(self) -> None:
        recipes = {path.name: path.stat().st_mtime_ns for path in self.kitty.recipes_dir.iterdir()}
        self.open(ALPHA)
        self.kitty.action("new_tab_with_cwd")
        self.wait_for_index(self.kitty, [ALPHA], ALPHA)
        self.assertEqual(len(workspace_tabs(self.kitty.ls(), ALPHA)), 3)

        self.close_active_workspace()
        self.wait_for_index(self.kitty, [], None)
        self.open(ALPHA)

        self.assertEqual(len(workspace_tabs(self.kitty.ls(), ALPHA)), 2, "alpha did not open from its recipe")
        self.assertEqual({path.name: path.stat().st_mtime_ns for path in self.kitty.recipes_dir.iterdir()}, recipes)


class MainKittyTest(SnapshotTestCase):
    def test_a_second_kitty_on_the_same_runtime_dir_neither_restores_nor_writes(self) -> None:
        self.open(ALPHA)
        self.wait_for_index(self.kitty, [ALPHA], ALPHA)
        files = state_files(self.kitty)

        with started_again(self.kitty) as second:
            second.workspaces.switch_to(GAMMA)
            self.assertEqual(settled(lambda: workspace_names(second), QUIET_S), [GAMMA])
            self.assertEqual(settled(lambda: state_files(self.kitty), QUIET_S), files)
            self.assertLogClean(second)

    def test_drawers_session_and_program_kitties_never_take_the_lock(self) -> None:
        self.assertFalse(lock_is_free(self.kitty), "the plain kitty is not the Main kitty")
        kill_hard(self.kitty)
        session = self.kitty.config_dir / "side.kitty-session"
        session.write_text("launch\n")
        for name, kitty in (
            ("drawer", lambda: private_drawer(self.kitty, WorkspaceKitty, f"ws-live-drawer-{os.getpid()}")),
            ("session", lambda: started_again(self.kitty, "--session", str(session), log_name="session.log")),
            ("program", lambda: started_again(self.kitty, "sh", log_name="program.log")),
        ):
            with self.subTest(kitty=name), kitty() as side:
                self.assertTrue(settled(lambda: lock_is_free(self.kitty), QUIET_S), f"the {name} kitty took the lock")
                self.assertEqual(state_files(self.kitty), {})
                self.assertLogClean(side)


class QuietTest(SnapshotTestCase):
    def test_a_burst_of_prompts_that_changes_nothing_writes_no_file(self) -> None:
        self.open(ALPHA)
        self.wait_for_index(self.kitty, [ALPHA], ALPHA)
        files = state_files(self.kitty)

        # What a shell with kitty's shell integration sends at each prompt: its title and its directory (OSC 2, OSC 7).
        prompt = r"printf '\033]2;prompt %s\007\033]7;file://%s%s\033\\' $n $(hostname) $PWD"
        type_text(self.kitty.address, f"for n in 1 2 3 4 5 6 7 8; do {prompt}; sleep 0.05; done\r")

        self.assertEqual(settled(lambda: state_files(self.kitty), 2 * QUIET_S), files)
        self.kitty.action("set_tab_title", "renamed")
        self.assertTrue(wait_until(lambda: state_files(self.kitty) != files), "the snapshots are no longer kept")


class BudgetTest(SnapshotTestCase):
    def measure(self, name: str) -> tuple[int, list[int], list[int]]:
        """(windows, ns per pass through the kitty object reader, ns per pass through `ls`) with `name` changing."""
        kitten = self.kitty.config_dir / "measure_snapshot_pass.py"
        kitten.write_text(_MEASURE_KITTEN.format(scripts=str(REPO / "scripts")))
        out = self.kitty.config_dir / "measured.json"
        out.unlink(missing_ok=True)
        self.kitty.action("kitten", str(kitten), name, str(out), str(_MEASURE_PASSES))
        self.assertTrue(
            wait_until(out.exists, 10.0), f"the measuring kitten never answered:\n{self.kitty.log.read_text()}"
        )
        measured = cast("dict[str, object]", json.loads(out.read_text()))
        return (
            cast("int", measured["windows"]),
            cast("list[int]", measured["objects"]),
            cast("list[int]", measured["ls"]),
        )

    def test_a_pass_with_one_changed_five_window_workspace_stays_within_budget(self) -> None:
        names = [f"w{n}" for n in range(8)]
        for name in names:
            self.kitty.add_recipe(name, 5)
        for windows, opened in ((21, names[:4]), (41, names[4:])):
            self.open(*opened)
            with self.subTest(windows=windows):
                counted, samples, ls_samples = self.measure(names[0])
                self.assertEqual(counted, windows)
                median, worst = statistics.median(samples) / 1e6, max(samples) / 1e6
                print(
                    f"\n  {windows} windows: pass median {median:.3f} ms, max {worst:.3f} ms;"
                    f" p90 {statistics.quantiles(samples, n=10)[-1] / 1e6:.3f} ms; through `ls` median {statistics.median(ls_samples) / 1e6:.3f} ms"
                )
                self.assertLess(median, BUDGET_S * 1e3)
                self.assertLess(statistics.quantiles(samples, n=10)[-1] / 1e6, BUDGET_S * 1e3)


if __name__ == "__main__":
    unittest.main()

"""Live `g s` tests: the Workspace kitten saves a recipe inside a private kitty through the snapshot writer.

Each test runs its own private kitty (live_support), whose windows run
`/bin/sh` without shell integration: a window's program is read from /proc,
except in the window whose shell reports its command as kitty's shell
integration does (OSC 133), whose report is used. nvim runs on private config
and data dirs, so it loads none of the user's config. The main-thread time of
`g s` is measured by a no-UI kitten inside the private kitty, as
test_live_snapshots.BudgetTest measures a pass. Runs only with
WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import json
import os
import shlex
import statistics
import tempfile
from pathlib import Path
from typing import Final, cast
from unittest import mock

from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import REPO, type_text, wait_until
from kitty_remote.tree import Window
from kitty_workspaces.adapter import RECIPE_SUFFIX
from kitty_workspaces.kitten_command import SAVE_RECIPE, SIDEBAR_TOGGLE
from kitty_workspaces.snapshot_pass import BUDGET_S
from kitty_workspaces.snapshot_writer import RECIPE_HEADER
from live_support import LiveWorkspaceTestCase, WorkspaceKitty, tab_sessions
from test_live_snapshots import foreground_commands, snapshots_dir, started_again, window_cwd

SAVED: Final = "saved"
"""An Ad-hoc Workspace whose windows run nvim, sleep, and a reported command."""
_MEASURE_RUNS: Final = 60
_MEASURE_KITTEN: Final = '''\
"""No-UI kitten for the live `g s` tests: times the Workspace kitten's save-recipe on kitty's main thread."""
import json
import os
import sys
import time
import traceback

sys.path.insert(0, {scripts!r})
from kitty_workspaces import kitten_app


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    out, runs, old_action = args[1], int(args[2]), args[3]
    try:
        samples = []
        for _ in range(runs):
            start = time.perf_counter_ns()
            kitten_app.main(["save-recipe"], boss)
            samples.append(time.perf_counter_ns() - start)
        # One sample: it takes 0.2-0.5 s, and more would outlast the remote-control call that runs this kitten.
        start = time.perf_counter_ns()
        boss.call_remote_control(None, ("action", old_action))
        result = {{"save": samples, "save_as_session": time.perf_counter_ns() - start}}
    except Exception:
        result = {{"error": traceback.format_exc()}}
    with open(out + ".new", "w") as file:
        json.dump(result, file)
    os.replace(out + ".new", out)


handle_result.no_ui = True
'''


def workspace_windows(kitty: WorkspaceKitty, name: str) -> list[Window]:
    """The windows of Workspace `name` in `kitty`, in tab order."""
    return [
        window
        for os_window in kitty.ls()
        for tab in os_window["tabs"]
        if tab_sessions(tab) == {name}
        for window in tab["windows"]
    ]


def programs(text: str) -> list[list[str]]:
    """The program each launch line of a session starts again: the words after `--`; [] for a shell."""
    found: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("launch"):
            words = shlex.split(line)
            found.append(words[words.index("--") + 1 :] if "--" in words else [])
    return found


class SaveRecipeTest(LiveWorkspaceTestCase):
    def setUp(self) -> None:
        private = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="kitty-live-nvim-")))
        self.enterContext(
            mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(private / "config"), "XDG_DATA_HOME": str(private)})
        )
        super().setUp()

    def run_in_new_window(self, kitty: WorkspaceKitty, name: str, command: str, runs: list[str]) -> None:
        """Type `command` into a new window of the active tab, and wait until its foreground process runs `runs`."""
        before = kitty.window_ids()
        kitty.action("launch", "--cwd=current")
        window = kitty.opened_since(before)
        self.assertIsNotNone(window, "no window opened")
        type_text(kitty.address, command + "\r")
        started = wait_until(
            lambda: any(runs in foreground_commands(w) for w in workspace_windows(kitty, name) if w["id"] == window)
        )
        self.assertTrue(started, f"{command!r} never ran {runs}")

    def start_programs(self, kitty: WorkspaceKitty, name: str) -> None:
        """Workspace `name` in the config dir: nvim, sleep, and `sleep` whose shell reports `nvim -R kitty.conf`."""
        kitty.workspaces.create(name, str(kitty.config_dir))
        self.assertTrue(wait_until(lambda: len(workspace_windows(kitty, name)) == 1), f"{name} did not open")
        type_text(kitty.address, "nvim kitty.conf\r")
        self.assertTrue(
            wait_until(
                lambda: any(["nvim", "kitty.conf"] in foreground_commands(w) for w in workspace_windows(kitty, name))
            ),
            "nvim never ran",
        )
        self.run_in_new_window(kitty, name, "sleep 600", ["sleep", "600"])
        # What kitty's shell integration sends when a command starts (OSC 133 C): `nvim -R kitty.conf`, though the
        # window runs `sleep`; the recipe takes the report, which the watcher keeps in every kitty.
        report = r"printf '\033]133;A\007\033]133;C;cmdline=nvim\\ -R\\ kitty.conf\007'"
        self.run_in_new_window(kitty, name, f"{report}; exec sleep 601", ["sleep", "601"])

    def recipe(self, kitty: WorkspaceKitty, name: str) -> Path:
        return kitty.recipes_dir / f"{name}{RECIPE_SUFFIX}"

    def test_g_s_keeps_resumable_programs_and_g_o_starts_them_fresh(self) -> None:
        self.start_programs(self.kitty, SAVED)

        self.kitty.kitten(SAVE_RECIPE)

        recipe = self.recipe(self.kitty, SAVED)
        self.assertTrue(wait_until(recipe.exists), "no recipe was written")
        text = recipe.read_text()
        self.assertTrue(text.startswith(RECIPE_HEADER), text)
        self.assertEqual(programs(text), [["nvim", "kitty.conf"], [], ["nvim", "-R", "kitty.conf"]])
        self.assertNotIn("lasting_tab_id", text)
        self.assertEqual([path.name for path in self.kitty.recipes_dir.glob(".*")], [], "a temporary file was left")

        for window in workspace_windows(self.kitty, SAVED):
            self.kitty.close_window(window["id"])
        self.assertTrue(wait_until(lambda: not self.tabs_of(SAVED)), f"{SAVED} stayed open")
        self.open(SAVED)  # what `g o` runs: goto_session on its recipe

        def running() -> list[list[list[str]]]:
            return [foreground_commands(window) for window in workspace_windows(self.kitty, SAVED)]

        self.assertTrue(
            wait_until(lambda: len(running()) == 3 and ["nvim", "kitty.conf"] in running()[0]), f"running {running()}"
        )
        self.assertTrue(wait_until(lambda: ["nvim", "-R", "kitty.conf"] in running()[2]), f"running {running()}")
        with self.subTest("the window that ran sleep is a shell in its directory"):
            shell = workspace_windows(self.kitty, SAVED)[1]
            self.assertNotIn(["sleep", "600"], foreground_commands(shell))
            self.assertEqual(window_cwd(shell), str(self.kitty.config_dir))
        self.assertLogClean(self.kitty)

    def test_g_s_in_a_kitty_that_is_not_the_main_kitty_takes_its_shells_reports_too(self) -> None:
        with started_again(self.kitty) as second:
            self.start_programs(second, SAVED)

            second.kitten(SAVE_RECIPE)

            recipe = self.recipe(second, SAVED)
            self.assertTrue(wait_until(recipe.exists), "no recipe was written")
            self.assertEqual(programs(recipe.read_text()), [["nvim", "kitty.conf"], [], ["nvim", "-R", "kitty.conf"]])
            self.assertFalse((snapshots_dir(second) / recipe.name).exists(), "a second kitty keeps no snapshots")
            self.assertLogClean(second)

    def test_a_failed_save_by_name_raises_back_through_remote_control(self) -> None:
        # The close prompt saves this way before closing: a save that fails must stop the close.
        with self.assertRaisesRegex(RemoteControlError, "No Workspace gone is open"):
            self.kitty.workspaces.save_recipe("gone", self.kitty.recipes_dir)
        self.assertFalse(self.recipe(self.kitty, "gone").exists())


class SaveRecipeBudgetTest(LiveWorkspaceTestCase):
    def measure(self) -> tuple[list[int], int]:
        """(ns per `g s` of the active Workspace, ns of one `save_as_session` of the same Workspace), inside kitty."""
        kitten = self.kitty.config_dir / "measure_save_recipe.py"
        kitten.write_text(_MEASURE_KITTEN.format(scripts=str(REPO / "scripts")))
        out = self.kitty.config_dir / "measured.json"
        out.unlink(missing_ok=True)
        name = self.active_workspace()
        old = f"save_as_session --save-only --match=session:^{name}$ {self.kitty.config_dir / 'old.kitty-session'}"
        self.kitty.action("kitten", str(kitten), str(out), str(_MEASURE_RUNS), shlex.quote(old))
        self.assertTrue(
            wait_until(out.exists, 30.0), f"the measuring kitten never answered:\n{self.kitty.log.read_text()}"
        )
        measured = cast("dict[str, object]", json.loads(out.read_text()))
        self.assertNotIn("error", measured, measured.get("error"))
        return cast("list[int]", measured["save"]), cast("int", measured["save_as_session"])

    def test_g_s_at_21_and_41_windows_stays_within_the_pass_budget(self) -> None:
        names = [f"w{n}" for n in range(8)]
        for name in names:
            self.kitty.add_recipe(name, 5)
        self.kitty.kitten(SIDEBAR_TOGGLE)  # so each save pushes the Sidebar its rows, as `g s` does
        for windows, opened in ((21, names[:4]), (41, names[4:])):
            self.open(*opened)
            with self.subTest(windows=windows):
                tree = self.kitty.ls()
                counted = sum(len(tab["windows"]) for os_window in tree for tab in os_window["tabs"])
                self.assertEqual(counted - 1, windows)  # the Sidebar's dock aside
                samples, old = self.measure()
                recipe = (self.kitty.recipes_dir / f"{opened[-1]}{RECIPE_SUFFIX}").read_text()
                self.assertTrue(recipe.startswith(RECIPE_HEADER), "g s did not save the recipe")
                median = statistics.median(samples) / 1e6
                p90 = statistics.quantiles(samples, n=10)[-1] / 1e6
                print(
                    f"\n  {windows} windows: g s median {median:.3f} ms, p90 {p90:.3f} ms,"
                    f" max {max(samples) / 1e6:.3f} ms; save_as_session {old / 1e6:.1f} ms"
                )
                self.assertLess(median, BUDGET_S * 1e3)
                self.assertLess(p90, BUDGET_S * 1e3)

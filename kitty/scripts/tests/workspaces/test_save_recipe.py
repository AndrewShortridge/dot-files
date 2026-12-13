"""Saving a Workspace recipe (`g s`): captured inside kitty as a snapshot pass captures, written in recipe mode."""

from __future__ import annotations

import io
import shlex
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from typing import Final
from unittest import mock

from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.kitty_recipes import KittyRecipes
from kitty_workspaces.resumable_programs import ResumableRules
from kitty_workspaces.save import NoActiveWorkspace, WorkspaceNotOpen, save_active, save_open
from kitty_workspaces.snapshot_fakes import FakeKittyBoss, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_writer import RECIPE_HEADER, TabCapture, WindowCapture, recipe_text, snapshot_text
from kitty_workspaces_reports import WindowReportStore

EDITORS: Final = ResumableRules(editors=frozenset({"nvim"}))


def launches(text: str) -> list[list[str]]:
    """Every launch line as kitty splits it."""
    return [shlex.split(line) for line in text.splitlines() if line.startswith("launch")]


def tab(lasting_tab_id: str, os_window: int, *windows: WindowCapture) -> TabCapture:
    return TabCapture(
        title="t",
        layout="tall",
        enabled_layouts=("tall",),
        layout_state="{}",
        windows=windows,
        active_window=0,
        last_focused_at=0.0,
        lasting_tab_id=lasting_tab_id,
        os_window=os_window,
    )


class RecipeTextTest(unittest.TestCase):
    def test_a_recipe_is_the_snapshot_text_without_lasting_tab_ids_or_os_window_marks(self) -> None:
        tabs = [
            tab("aaaa", 0, WindowCapture(1, "/a", ("nvim", "x")), WindowCapture(2, "/b", ("sleep", "600"))),
            tab("bbbb", 1, WindowCapture(3, "/c")),
        ]
        snapshot, recipe = snapshot_text(tabs, EDITORS), recipe_text(tabs, EDITORS)

        self.assertTrue(recipe.startswith(RECIPE_HEADER + "\n"))
        self.assertNotIn("lasting_tab_id", recipe)
        self.assertNotIn("# os_window", recipe)
        kept = [line for line in snapshot.splitlines()[1:] if not line.startswith("# os_window")]
        self.assertEqual(
            recipe.splitlines()[1:],
            [line.replace(" --var=lasting_tab_id=aaaa", "").replace(" --var=lasting_tab_id=bbbb", "") for line in kept],
        )
        self.assertEqual(
            [words[words.index("--") + 1 :] if "--" in words else [] for words in launches(recipe)],
            [["nvim", "x"], [], []],
        )


class KittyRecipesTest(unittest.TestCase):
    """The save use case over kitty's own objects, as the Workspace kitten runs it inside kitty."""

    def setUp(self) -> None:
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="ws-recipes-")))
        self.told: list[str] = []
        self.reports = WindowReportStore()
        # alpha: window 1 runs nvim, window 2 sleep, window 3 never reported (read from its process, the test's).
        self.boss: FakeKittyBoss = kitty_boss([kitty_tab(1, "alpha", 1, 2, 3), kitty_tab(2, "beta", 4)])
        self.reports.cwd_reported(1, "/proj")
        self.reports.command_started(1, "nvim kitty.conf")
        self.reports.cwd_reported(2, "/proj/sub")
        self.reports.command_started(2, "sleep 600")

    def recipes(self) -> KittyRecipes:
        return KittyRecipes(self.boss, self.reports, lambda: self.told.append("changed"))

    def saved(self, name: str) -> str:
        return (self.directory / f"{name}.kitty-session").read_text()

    def test_the_active_workspace_is_saved_with_its_resumable_programs_and_shells_in_their_directories(self) -> None:
        recipes = self.recipes()
        with mock.patch.object(KittyRecipes, "rules", return_value=EDITORS):
            save_active(recipes, self.directory)

        recipe = self.saved("alpha")
        self.assertTrue(recipe.startswith(RECIPE_HEADER))
        (one, two, three) = launches(recipe)
        self.assertEqual(one[2:], ["--cwd=/proj", "--", "nvim", "kitty.conf"])
        self.assertEqual(two[2:], ["--cwd=/proj/sub"])
        self.assertEqual(three[2:], [f"--cwd={Path.cwd()}"])
        self.assertNotIn("lasting_tab_id", recipe)
        self.assertEqual(self.told, ["changed"])
        self.assertEqual(sorted(path.name for path in self.directory.iterdir()), ["alpha.kitty-session"])

    def test_a_save_replaces_an_older_recipe(self) -> None:
        (self.directory / "beta.kitty-session").write_text("old\n")
        save_open(self.recipes(), "beta", self.directory)
        self.assertTrue(self.saved("beta").startswith(RECIPE_HEADER))
        self.assertEqual(len(launches(self.saved("beta"))), 1)

    def test_with_kittys_internals_moved_the_save_reads_ls_and_writes_the_same_recipe(self) -> None:
        save_open(self.recipes(), "alpha", self.directory)
        through_objects = self.saved("alpha")
        moved = KittyInternalsChanged("kitty moved")
        with mock.patch.object(KittyObjectReader, "read", side_effect=moved), redirect_stderr(io.StringIO()):
            save_open(self.recipes(), "alpha", self.directory)
        self.assertEqual(self.saved("alpha"), through_objects)

    def test_a_tab_of_no_workspace_or_a_workspace_not_open_saves_nothing(self) -> None:
        self.boss = kitty_boss([kitty_tab(1, "", 1), kitty_tab(2, "alpha", 2)])
        with self.assertRaises(NoActiveWorkspace):
            save_active(self.recipes(), self.directory)
        with self.assertRaises(WorkspaceNotOpen):
            save_open(self.recipes(), "gone", self.directory)
        self.assertEqual((list(self.directory.iterdir()), self.told), ([], []))


if __name__ == "__main__":
    unittest.main()

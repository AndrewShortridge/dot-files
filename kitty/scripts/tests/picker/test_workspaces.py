"""The Workspace picker's Picker source over the Workspaces fakes: its rows, their order, running one, recipes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from float_fakes import PANE_ID, ActionRunningBoss, Kitty
from kitty_float.host import KittyInternalsMissing
from kitty_workspaces.adapter import RECIPE_SUFFIX
from kitty_workspaces.fakes import FakeWorkspaces, snapshot
from picker_fakes import BareBoss
from pickers.files import visible_stems
from pickers.protocol import Field
from pickers.source import Opening
from pickers.workspaces import RECIPE, WorkspacePicker, source

OTHER_OS_WINDOW_PANE = 9
"""A window in another OS window than the Target window's."""


def picker(
    *workspaces: str | None, recipes: tuple[str, ...] = (), ranks: dict[str, int] | None = None
) -> tuple[WorkspacePicker, FakeWorkspaces]:
    """The Workspace picker over the Target window PANE_ID, in an OS window with one tab per entry of `workspaces`,
    beside another OS window holding the Workspace `elsewhere`."""
    fake = FakeWorkspaces(
        {
            PANE_ID: snapshot(*workspaces, active=next((w for w in workspaces if w), None)),
            OTHER_OS_WINDOW_PANE: snapshot("elsewhere", active="elsewhere"),
        }
    )
    return WorkspacePicker(fake, PANE_ID, recipes, ranks or {}), fake


def titles(workspace_picker: WorkspacePicker) -> list[str]:
    return [row.title for row in workspace_picker.rows()]


class RowsTest(unittest.TestCase):
    def test_open_workspaces_in_workspace_order_then_the_recipes_marked_recipe(self) -> None:
        workspace_picker, _ = picker("alpha", "beta", "alpha", recipes=("gamma",))
        rows = workspace_picker.rows()
        self.assertEqual([row.title for row in rows], ["alpha", "beta", "gamma"])
        self.assertEqual([row.cells for row in rows], [(), (), (Field(RECIPE, search=True),)])

    def test_a_recipe_whose_workspace_is_open_is_listed_once_as_open(self) -> None:
        workspace_picker, _ = picker("beta", "alpha", recipes=("alpha", "gamma"))
        rows = workspace_picker.rows()
        self.assertEqual([row.title for row in rows], ["beta", "alpha", "gamma"])
        self.assertEqual(rows[1].cells, ())

    def test_only_the_target_windows_os_window_and_tabs_of_no_workspace_left_out(self) -> None:
        workspace_picker, _ = picker(None, "alpha", None)
        self.assertEqual(titles(workspace_picker), ["alpha"])

    def test_a_target_window_in_no_os_window_lists_the_recipes(self) -> None:
        fake = FakeWorkspaces({})
        self.assertEqual(titles(WorkspacePicker(fake, PANE_ID, ("gamma",), {})), ["gamma"])

    def test_the_workspaces_run_before_come_first_most_frecent_first_with_their_ranks(self) -> None:
        workspace_picker, _ = picker("alpha", "beta", "delta", recipes=("gamma",), ranks={"alpha": 1, "gamma": 2})
        rows = workspace_picker.rows()
        self.assertEqual(
            [(row.title, row.frecency) for row in rows], [("gamma", 2), ("alpha", 1), ("beta", 0), ("delta", 0)]
        )


class RunTest(unittest.TestCase):
    def test_an_open_workspace_and_a_recipe_both_go_through_the_ports_switch(self) -> None:
        workspace_picker, fake = picker("alpha", "beta", recipes=("gamma",), ranks={"beta": 1})
        kitty = Kitty()
        boss = ActionRunningBoss(kitty.boss.window_id_map)
        for row in range(3):
            workspace_picker.run(boss, kitty.pane, row)
        self.assertEqual(fake.calls, [("switch_to", "beta"), ("switch_to", "alpha"), ("switch_to", "gamma")])
        self.assertEqual(boss.ran, [], "no kitty action of its own")

    def test_a_run_is_recorded_under_the_workspaces_name(self) -> None:
        workspace_picker, _ = picker("alpha", recipes=("beta proj",))
        self.assertEqual([workspace_picker.usage_key(row) for row in range(2)], ["alpha", "beta proj"])


class RecipeNamesTest(unittest.TestCase):
    def test_the_stems_of_the_recipe_files_sorted_hidden_files_other_suffixes_and_directories_left_out(self) -> None:
        recipes_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("gamma.kitty-session", "beta proj.kitty-session", ".hidden.kitty-session", "notes.txt"):
            (recipes_dir / name).write_text("new_tab\n")
        (recipes_dir / "folder.kitty-session").mkdir()
        self.assertEqual(visible_stems(recipes_dir, RECIPE_SUFFIX), ["beta proj", "gamma"])

    def test_a_missing_recipes_dir_has_no_recipes(self) -> None:
        missing = Path(self.enterContext(tempfile.TemporaryDirectory())) / "workspaces"
        self.assertEqual(visible_stems(missing, RECIPE_SUFFIX), [])


class SourceTest(unittest.TestCase):
    def test_a_boss_that_cannot_run_remote_control_commands_is_named(self) -> None:
        opening = Opening(BareBoss(), PANE_ID, {})
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.call_remote_control`"):
            source(opening)


if __name__ == "__main__":
    unittest.main()

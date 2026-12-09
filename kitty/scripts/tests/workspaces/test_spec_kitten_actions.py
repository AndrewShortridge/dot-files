"""The which-key spec against the Workspace code: the chords running the kitten, and the overlay it owns.

The spec (kittens/which_key_spec.py) stays literal data, so nothing else ties
its `g` actions and tab moves to `kitten_app.run` or the create overlay's
program. `g o` runs the Picker kitten instead (scripts/tests/picker/test_commands.py
checks it).
"""

from __future__ import annotations

import os
import runpy
import shlex
import unittest
from pathlib import Path
from typing import cast

from kitty_workspaces import kitten_app
from kitty_workspaces.fakes import FakeRecipes, FakeTabBar, FakeWorkspaces, boss_with_dock, snapshot
from kitty_workspaces.kitten_command import CLOSE, KITTEN_PATH, LAST, MOVE_TAB_BACKWARD, MOVE_TAB_FORWARD
from which_key_live import LIVE_CONFIG

SCRIPTS = Path(KITTEN_PATH).parent
CONFIG_DIR = SCRIPTS.parent
"""This checkout: the live config (LIVE_CONFIG) or a worktree of it."""
PICKER_KITTEN = SCRIPTS / "picker_kitten.py"
SPEC_PATH = CONFIG_DIR / "kittens" / "which_key_spec.py"
SIDEBAR_ID = 7


def in_checkout(action: str) -> list[str]:
    """`action` split as kitty's action parser splits it, its paths into the live config pointing into this checkout."""
    return shlex.split(action.replace(f"{LIVE_CONFIG}/", f"{CONFIG_DIR}/"))


def spec_actions() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The top-level and the `g` group's actions by key, split by in_checkout."""
    spec = cast("list[dict[str, object]]", runpy.run_path(str(SPEC_PATH))["SPEC"])
    top = {cast("str", entry["key"]): in_checkout(cast("str", entry["action"])) for entry in spec if "action" in entry}
    group = next(entry for entry in spec if entry["key"] == "g")
    children = cast("list[dict[str, str]]", group["children"])
    return top, {child["key"]: in_checkout(child["action"]) for child in children}


def g_actions() -> dict[str, list[str]]:
    """The `g` group's actions by key, split by in_checkout."""
    return spec_actions()[1]


class SpecKittenActionsTest(unittest.TestCase):
    def test_every_workspace_kitten_action_is_accepted_by_the_workspace_kitten(self) -> None:
        top, group = spec_actions()
        # Every kitten in `g` but the Workspace picker is the Workspace kitten; at the top level, other kittens run too.
        actions = [action for action in group.values() if action[0] == "kitten" and action[1] != str(PICKER_KITTEN)]
        self.assertTrue(actions, "the `g` group runs no kitten")
        actions += [action for action in top.values() if action[:2] == ["kitten", KITTEN_PATH]]
        for _, path, *subcommand in actions:
            with self.subTest(subcommand=subcommand):
                self.assertEqual(path, KITTEN_PATH)
                here = snapshot("a", "b", active="b", sidebar=SIDEBAR_ID)
                workspaces = FakeWorkspaces({None: here, SIDEBAR_ID: here}, sidebars=[SIDEBAR_ID])
                tab_bar = FakeTabBar({1: "a", 2: "b", 3: None}, [1, 2, 3], active=2, last_switched="b")
                recipes = FakeRecipes({"a": (), "b": ()}, active="b", home=Path("/recipes"))
                kitten_app.run(subcommand, workspaces, boss_with_dock(SIDEBAR_ID), recipes, tab_bar)

    def test_the_tab_moves_run_the_workspace_kitten(self) -> None:
        top, _ = spec_actions()
        self.assertEqual(top["shift+n"], ["kitten", KITTEN_PATH, MOVE_TAB_FORWARD])
        self.assertEqual(top["shift+p"], ["kitten", KITTEN_PATH, MOVE_TAB_BACKWARD])

    def test_g_c_launches_the_create_overlay_in_the_current_directory(self) -> None:
        launch, *options, program = g_actions()["c"]
        self.assertEqual((launch, options), ("launch", ["--type=overlay", "--cwd=current"]))
        self.assertEqual(program, str(SCRIPTS / "workspace_create.py"))
        self.assertTrue(os.access(program, os.X_OK), f"{program} is not executable")

    def test_g_x_closes_through_the_workspace_kitten(self) -> None:
        self.assertEqual(g_actions()["x"], ["kitten", KITTEN_PATH, CLOSE])

    def test_g_0_goes_to_the_last_workspace_through_the_workspace_kitten(self) -> None:
        self.assertEqual(g_actions()["0"], ["kitten", KITTEN_PATH, LAST])


if __name__ == "__main__":
    unittest.main()

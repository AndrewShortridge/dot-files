"""The which-key spec against the Workspace code: the `g` chords name the kitten, recipes dir and overlay it owns.

The spec (kittens/which_key_spec.py) stays literal data, so nothing else ties
its `g` actions to `kitten_app.run`, adapter.RECIPES_DIR or the create
overlay's program.
"""

from __future__ import annotations

import os
import runpy
import shlex
import unittest
from pathlib import Path
from typing import cast

from kitty_workspaces import kitten_app
from kitty_workspaces.adapter import RECIPES_DIR
from kitty_workspaces.fakes import FakeWorkspaces, boss_with_dock, snapshot
from kitty_workspaces.kitten_command import KITTEN_PATH

SCRIPTS = Path(KITTEN_PATH).parent
CONFIG_DIR = SCRIPTS.parent
"""This repo: the user's kitty config dir."""
SPEC_PATH = CONFIG_DIR / "kittens" / "which_key_spec.py"
SIDEBAR_ID = 7


def g_actions() -> dict[str, list[str]]:
    """The `g` group's actions by key, split as kitty's action parser splits them."""
    spec = cast("list[dict[str, object]]", runpy.run_path(str(SPEC_PATH))["SPEC"])
    group = next(entry for entry in spec if entry["key"] == "g")
    children = cast("list[dict[str, str]]", group["children"])
    return {child["key"]: shlex.split(child["action"]) for child in children}


class SpecKittenActionsTest(unittest.TestCase):
    def test_every_g_kitten_action_is_accepted_by_the_workspace_kitten(self) -> None:
        actions = [action for action in g_actions().values() if action[0] == "kitten"]
        self.assertTrue(actions, "the `g` group runs no kitten")
        for _, path, *subcommand in actions:
            with self.subTest(subcommand=subcommand):
                self.assertEqual(path, KITTEN_PATH)
                here = snapshot("a", "b", active="b", sidebar=SIDEBAR_ID)
                workspaces = FakeWorkspaces({None: here, SIDEBAR_ID: here}, sidebars=[SIDEBAR_ID])
                kitten_app.run(subcommand, workspaces, boss_with_dock(SIDEBAR_ID), lambda: Path("/recipes"))

    def test_g_o_opens_the_picker_over_the_recipes_dir(self) -> None:
        self.assertEqual(g_actions()["o"], ["goto_session", str(CONFIG_DIR / RECIPES_DIR)])

    def test_g_c_launches_the_create_overlay_in_the_current_directory(self) -> None:
        launch, *options, program = g_actions()["c"]
        self.assertEqual((launch, options), ("launch", ["--type=overlay", "--cwd=current"]))
        self.assertEqual(program, str(SCRIPTS / "workspace_create.py"))
        self.assertTrue(os.access(program, os.X_OK), f"{program} is not executable")


if __name__ == "__main__":
    unittest.main()

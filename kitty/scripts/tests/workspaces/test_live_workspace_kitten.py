"""Live: the Workspace kitten in a kitty whose watchers imported a stale copy of the Workspace code at startup."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import REPO, wait_until
from kitty_workspaces.adapter import RECIPE_SUFFIX
from kitty_workspaces.kitten_command import SAVE_RECIPE
from live_support import ALPHA, private_kitty, skip_unless_live_workspaces

STALE_MARK: Final = "kitten_command made stale"
STALE_WATCHER: Final = f"""\
# Makes kitty's own copy of kitten_command look as it did before SAVE_RECIPE existed.
import sys

sys.path.append({str(REPO / "scripts")!r})
from kitty_workspaces import kitten_command

del kitten_command.SAVE_RECIPE
print({STALE_MARK!r}, flush=True)
"""


@skip_unless_live_workspaces
class StaleKittyTest(unittest.TestCase):
    def test_the_kitten_saves_the_recipe_with_the_code_on_disk(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="ws-live-stale-")))
        watcher = scratch / "stale_watcher.py"
        watcher.write_text(STALE_WATCHER)
        kitty = self.enterContext(private_kitty(autostart_sidebar=True, extra_watchers=[watcher]))
        kitty.add_recipe(ALPHA, 1)
        recipe = kitty.recipes_dir / f"{ALPHA}{RECIPE_SUFFIX}"
        written = recipe.read_text()
        kitty.workspaces.switch_to(ALPHA)
        self.assertIn(STALE_MARK, kitty.log.read_text())

        kitty.kitten(SAVE_RECIPE)

        self.assertTrue(wait_until(lambda: recipe.read_text() != written), "the recipe was not saved")


if __name__ == "__main__":
    unittest.main()

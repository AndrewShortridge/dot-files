"""Live which-key test with Workspaces: `g s` saves the Workspace recipe through the popup (ctrl+space) in a private kitty.

The test opens the popup as the ctrl+space map does (live_testing.open_which_key: the float kitten launching the
which-key overlay, both from this checkout) and types the chord into it, so the action runs the way the user's does:
in kitty, against the window the popup opened over, once the popup has closed. The popup's own live tests are
scripts/tests/float/test_live_which_key_popup.py. Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from kitty_remote.live_testing import open_which_key, wait_until
from kitty_workspaces.adapter import RECIPE_SUFFIX
from live_support import ALPHA, LiveWorkspaceTestCase
from which_key_live import checkout_ctrl_space, which_key_copy


class WhichKeyWorkspaceTest(LiveWorkspaceTestCase):
    def test_g_s_saves_the_workspace_recipe_without_the_popup(self) -> None:
        self.open(ALPHA)
        recipe = self.kitty.recipes_dir / f"{ALPHA}{RECIPE_SUFFIX}"
        handwritten = recipe.read_text()
        with checkout_ctrl_space():
            popup = open_which_key(self.kitty, which_key_copy(self.kitty))

        self.kitty.press("g")
        self.assertTrue(wait_until(lambda: "save workspace recipe" in self.kitty.screen_text(popup)), "no `g` group")
        self.kitty.press("s")

        self.assertTrue(wait_until(lambda: recipe.read_text() != handwritten), "the recipe was not saved")
        saved = recipe.read_text()
        self.assertNotIn("which_key", saved)
        self.assertNotIn("kitty_float", saved)
        self.assertNotIn("--type=overlay", saved)

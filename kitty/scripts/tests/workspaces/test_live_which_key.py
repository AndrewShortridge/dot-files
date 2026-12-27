"""Live Leader chord test with Workspaces: `ctrl+space g s` saves the Workspace recipe in a private kitty.

The private kitty runs this checkout's ctrl+space map (the launcher) and Chord spec (which_key_live.checkout_leader_map);
the chord's keys are handed to kitty's key dispatch on the active window, in one turn of kitty's main loop, as typed at
once, so the action runs the way the user's does: in kitty, against the window ctrl+space was pressed in. Runs only
with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from kitty_remote.live_testing import KeyPress, wait_until
from kitty_workspaces.adapter import RECIPE_SUFFIX
from live_support import ALPHA, LiveWorkspaceTestCase
from which_key_live import LEADER, checkout_leader_map


class LeaderChordWorkspaceTest(LiveWorkspaceTestCase):
    def more_conf(self) -> tuple[str, ...]:
        return (checkout_leader_map(self),)

    def test_ctrl_space_g_s_saves_the_workspace_recipe(self) -> None:
        self.open(ALPHA)
        recipe = self.kitty.recipes_dir / f"{ALPHA}{RECIPE_SUFFIX}"
        handwritten = recipe.read_text()

        self.kitty.dispatch_keys([LEADER, KeyPress.typing("g"), KeyPress.typing("s")])

        self.assertTrue(wait_until(lambda: recipe.read_text() != handwritten), "the recipe was not saved")
        self.assertLogClean(self.kitty)

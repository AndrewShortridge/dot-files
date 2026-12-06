"""Live which-key tests: chords dispatched through the real which-key popup (ctrl+space) in a private kitty.

Each test opens the popup as the ctrl+space map does and types the chord into
it (live_support.open_which_key), so the action runs the way the user's does:
from the popup's detached dispatch, after the popup has closed.
Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from kitty_remote.live_testing import poll, wait_until
from kitty_remote.tree import windows
from kitty_workspaces.adapter import RECIPE_SUFFIX
from live_support import ALPHA, LiveWorkspaceTestCase, dock_text, open_which_key, which_key_with_chord

BROKEN_ERROR: Final = "broken on purpose"


class WhichKeyDispatchTest(LiveWorkspaceTestCase):
    def dispatch_log(self) -> Path:
        """The which-key dispatch log under the private kitty's XDG_CACHE_HOME."""
        return self.kitty.config_dir / "cache" / "which_key" / "dispatch.log"

    def test_g_s_saves_the_workspace_recipe_without_the_popup(self) -> None:
        self.open(ALPHA)
        recipe = self.kitty.recipes_dir / f"{ALPHA}{RECIPE_SUFFIX}"
        handwritten = recipe.read_text()
        popup = open_which_key(self.kitty)

        self.kitty.press("g")
        self.assertTrue(wait_until(lambda: "save workspace recipe" in dock_text(self.kitty, popup)), "no `g` group")
        self.kitty.press("s")

        self.assertTrue(wait_until(lambda: recipe.read_text() != handwritten), "the recipe was not saved")
        saved = recipe.read_text()
        self.assertNotIn("which_key", saved)
        self.assertNotIn("--type=overlay", saved)
        self.assertFalse(self.dispatch_log().exists())

    def test_a_failing_action_shows_its_error_in_kitty_and_logs_it(self) -> None:
        broken = self.kitty.config_dir / "broken_kitten.py"
        broken.write_text(f"raise RuntimeError({BROKEN_ERROR!r})\n")
        action = f"kitten {broken}"
        open_which_key(self.kitty, which_key_with_chord(self.kitty, "z", action))
        before = {window["id"] for window in windows(self.kitty.ls())}

        self.kitty.press("z")

        def failure_window() -> int | None:
            # The popup is gone by now: the only new window is the failure report.
            return next((window["id"] for window in windows(self.kitty.ls()) if window["id"] not in before), None)

        window_id = poll(failure_window, timeout_s=5)
        assert window_id is not None, "no failure window opened"
        self.assertTrue(wait_until(lambda: BROKEN_ERROR in dock_text(self.kitty, window_id)))
        shown = dock_text(self.kitty, window_id)
        self.assertIn(f"which-key: `{action}` failed:", shown)
        self.assertIn(str(self.dispatch_log()), shown)
        logged = self.dispatch_log().read_text()
        self.assertIn(f"which-key: `{action}` failed:", logged)
        self.assertIn(BROKEN_ERROR, logged)

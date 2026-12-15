"""Live `g x` tests: the Workspace kitten's `close` on Workspaces with and without a recipe, and on a tab of none.

Each test runs its own private kitty (live_support.LiveWorkspaceTestCase: it
shows an OS window for a moment and may take keyboard focus) holding one plain
tab, with the Workspace recipes alpha, `beta proj` and gamma in its own
recipes dir. The kitten is run as the `g x` binding runs it.
Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from typing import Final

from kitty_remote.live_testing import settled, type_text, wait_until
from kitty_workspaces.adapter import CLOSE_PROGRAM, recipe_path
from kitty_workspaces.close import close_question
from kitty_workspaces.kitten_command import CLOSE
from live_support import ALPHA, BETA, LiveWorkspaceTestCase

FRESH: Final = "fresh"
"""An Ad-hoc Workspace: one with no recipe."""
NO_WINDOW_S: Final = 1.0
"""How long a window that should not open is waited for."""


class CloseTest(LiveWorkspaceTestCase):
    def open_fresh(self) -> None:
        """Open the Ad-hoc Workspace FRESH next to alpha, with two tabs, and make it active."""
        self.open(ALPHA)
        self.kitty.workspaces.create(FRESH, str(self.kitty.config_dir))
        self.kitty.action("new_tab_with_cwd")
        self.assertTrue(wait_until(lambda: len(self.tabs_of(FRESH)) == 2), "fresh never got its second tab")

    def close_prompt(self) -> int:
        """`g x` on the Ad-hoc Workspace FRESH; the close prompt's window id once it asks."""
        before = self.kitty.window_ids()
        self.kitty.kitten(CLOSE)
        prompt = self.kitty.opened_since(before)
        assert prompt is not None, "no close prompt opened"
        question = close_question(FRESH).rstrip()
        asked = wait_until(lambda: question in self.kitty.screen_text(prompt))
        self.assertTrue(asked, f"the prompt never asked: {self.kitty.screen_text(prompt)!r}")
        return prompt

    def assertClosed(self, window_id: int) -> None:
        closed = wait_until(lambda: window_id not in self.kitty.window_ids())
        self.assertTrue(closed, f"window {window_id} stayed open")

    def assertNothingOpened(self, before: set[int]) -> None:
        self.assertIsNone(self.kitty.opened_since(before, NO_WINDOW_S), "a window opened")

    def test_a_workspace_with_a_recipe_closes_with_no_prompt(self) -> None:
        self.open(ALPHA, BETA)
        remaining = [self.os_window()["tabs"][0]["id"], *self.tabs_of(ALPHA)]
        before = self.kitty.window_ids()

        self.kitty.kitten(CLOSE)

        self.assertTrue(wait_until(lambda: not self.tabs_of(BETA)), f"{BETA} stayed open")
        self.assertEqual(self.tab_ids(), remaining)
        self.assertNothingOpened(before)
        self.assertLogClean(self.kitty)

    def test_no_closes_an_ad_hoc_workspace_without_saving(self) -> None:
        self.open_fresh()
        prompt = self.close_prompt()

        type_text(self.kitty.address, "n\r")

        self.assertClosed(prompt)
        self.assertTrue(wait_until(lambda: not self.tabs_of(FRESH)), f"{FRESH} stayed open")
        self.assertEqual(len(self.tabs_of(ALPHA)), 2)
        self.assertFalse(recipe_path(self.kitty.recipes_dir, FRESH).exists())
        self.assertLogClean(self.kitty)

    def test_esc_leaves_an_ad_hoc_workspace_open(self) -> None:
        self.open_fresh()
        tab_ids = self.tab_ids()
        prompt = self.close_prompt()

        type_text(self.kitty.address, "\x1b")

        self.assertClosed(prompt)
        self.assertEqual(settled(self.tab_ids), tab_ids)
        self.assertEqual(self.active_workspace(), FRESH)
        self.assertFalse(recipe_path(self.kitty.recipes_dir, FRESH).exists())

    def test_yes_saves_the_recipe_then_closes_and_g_o_opens_it_again(self) -> None:
        self.open_fresh()
        prompt = self.close_prompt()

        type_text(self.kitty.address, "y\r")

        self.assertClosed(prompt)
        self.assertTrue(wait_until(lambda: not self.tabs_of(FRESH)), f"{FRESH} stayed open")
        recipe = recipe_path(self.kitty.recipes_dir, FRESH)
        self.assertTrue(recipe.is_file(), "no recipe was written")
        self.assertNotIn(CLOSE_PROGRAM, recipe.read_text(), "the close prompt was saved into the recipe")
        self.open(FRESH)  # what `g o` runs on the picked recipe
        self.assertTrue(wait_until(lambda: len(self.tabs_of(FRESH)) == 2), self.tab_ids())
        self.assertEqual(self.active_workspace(), FRESH)
        self.assertLogClean(self.kitty)

    def test_a_tab_of_no_workspace_is_left_as_close_session_dot_leaves_it(self) -> None:
        self.open(ALPHA)
        plain = self.os_window()["tabs"][0]["windows"][0]["id"]
        self.kitty.focus_window(plain)
        self.assertTrue(wait_until(lambda: self.active_workspace() is None), "the plain tab never became active")
        tab_ids = self.tab_ids()
        before = self.kitty.window_ids()

        self.kitty.kitten(CLOSE)
        self.assertNothingOpened(before)
        after_kitten = settled(self.tab_ids)
        self.kitty.action("close_session", ".")

        self.assertEqual(after_kitten, tab_ids)
        self.assertEqual(settled(self.tab_ids), tab_ids)
        self.assertLogClean(self.kitty)

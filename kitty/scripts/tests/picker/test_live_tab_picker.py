"""Live Tab picker tests: the kitten, the launcher, kitty's own tabs and focus, the Workspaces port's switch and the
installed kitty-picker in a private kitty set up for Workspaces (scripts/tests/workspaces/live_support.py).

The picker opens the way `ctrl+space > F` runs it (the kitten through
`action`), over the active window of the Workspace switched to last. The
picker closes on focus loss, so kitty's OS window gets compositor focus first.
Needs the binary installed (`cargo install --path crates/kitty_picker --root
~/.local`) and runs only with PICKER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from typing import Final

from kitty_remote.live_testing import poll, screen_text_lines, skip_unless_live, wait_until
from live_support import ALPHA, BETA
from picker_live import MARKER, OpenWorkspacesCase, open_picker

ALPHA_TAB: Final = f"{ALPHA} 1"
BETA_TAB: Final = f"{BETA} 1"
"""The titles of the recipes' one tab each (live_support's recipes name their tabs `<Workspace> <n>`)."""


def recipe_rows(lines: list[str] | None) -> list[str] | None:
    """The lines of `lines` naming alpha's or beta's tab, top first, once both show; None otherwise, for `poll`."""
    named = [line for line in lines or [] if ALPHA_TAB in line or BETA_TAB in line]
    return named if len(named) == 2 else None


@skip_unless_live("PICKER_LIVE")
class LiveTabPickerTest(OpenWorkspacesCase):
    """A private kitty with a plain tab, then alpha and `beta proj` opened from their recipes, `beta proj` last."""

    recipes = (ALPHA, BETA)

    def rows(self, picker: int) -> list[str]:
        """The picker's rows of alpha's and beta's tabs once it shows them, top first."""
        listed = poll(lambda: recipe_rows(screen_text_lines(self.kitty, picker)))
        assert listed is not None, self.kitty.screen_text(picker)
        return listed

    def test_the_tab_left_last_is_on_top_and_enter_switches_to_its_workspace(self) -> None:
        self.assertEqual(self.kitty.active_window(), self.window_of(BETA))
        alpha = self.window_of(ALPHA)
        picker = open_picker(self, self.kitty, "tabs")

        top, bottom = self.rows(picker)
        self.assertIn(f"{MARKER} {ALPHA_TAB}", top, "alpha's tab, left last, is on top and selected")
        self.assertGreaterEqual(top.count(ALPHA), 2, f"its Workspace shows beside it: {top}")
        self.assertIn(BETA_TAB, bottom, "the Target window's tab comes last")

        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertActive(ALPHA)
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == alpha), self.kitty.active_window())

        self.kitty.action("goto_session", "-1")
        self.assertActive(BETA)
        self.assertLogClean(self.kitty)

    def test_a_tab_closed_while_the_picker_is_open_is_gone_in_kittys_error_window(self) -> None:
        alpha = self.window_of(ALPHA)
        tab = self.tab_of(ALPHA)
        picker = open_picker(self, self.kitty, "tabs")
        self.rows(picker)
        self.kitty.close_window(alpha)
        self.assertTrue(wait_until(lambda: alpha not in self.kitty.window_ids()), "alpha's tab stayed open")
        self.assertEnterShowsError(picker, f"tab {tab} is gone")

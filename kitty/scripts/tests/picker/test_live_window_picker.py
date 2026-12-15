"""Live Window picker tests: the kitten, the launcher, kitty's own windows and focus, the Workspaces port's switch and
the installed kitty-picker in a private kitty set up for Workspaces (scripts/tests/workspaces/live_support.py).

The picker opens the way `ctrl+shift+i` runs it (the kitten through `action`),
over the active window of the Workspace switched to last. The picker closes on
focus loss, so kitty's OS window gets compositor focus first. Needs the binary
installed (`cargo install --path crates/kitty_picker --root ~/.local`) and runs
only with PICKER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from typing import Final

from kitty_remote.live_testing import poll, skip_unless_live, wait_until
from live_support import ALPHA, BETA
from picker_live import MARKER, OpenWorkspacesCase, open_picker, screen_lines

ROW: Final = " › "
"""What every Window picker row's title holds, between its tab and its window title."""


@skip_unless_live("PICKER_LIVE")
class LiveWindowPickerTest(OpenWorkspacesCase):
    """A private kitty with a plain tab, then alpha and `beta proj` opened from their recipes, `beta proj` last."""

    recipes = (ALPHA, BETA)

    def rows(self, picker: int, count: int) -> list[str]:
        """The picker's `count` rows once it shows them, top first."""
        listed = poll(lambda: [line for line in screen_lines(self.kitty, picker) or [] if ROW in line] or None)
        assert listed is not None and len(listed) == count, self.kitty.screen_text(picker)
        return listed

    def test_the_window_left_last_is_on_top_and_enter_switches_to_its_workspace(self) -> None:
        target = self.kitty.active_window()
        self.assertEqual(target, self.window_of(BETA))
        alpha = self.window_of(ALPHA)
        picker = open_picker(self, self.kitty, "windows")

        rows = self.rows(picker, 3)
        self.assertIn(f"{MARKER} {ALPHA} 1{ROW}", rows[0], "alpha's window, left last, is on top and selected")
        self.assertGreaterEqual(rows[0].count(ALPHA), 2, f"its Workspace shows beside it: {rows[0]}")
        self.assertIn(f"{BETA} 1{ROW}", rows[2], "the Target window comes last")

        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertActive(ALPHA)
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == alpha), self.kitty.active_window())

        self.kitty.action("goto_session", "-1")
        self.assertActive(BETA)
        self.assertLogClean(self.kitty)

    def test_a_window_closed_while_the_picker_is_open_is_gone_in_kittys_error_window(self) -> None:
        alpha = self.window_of(ALPHA)
        picker = open_picker(self, self.kitty, "windows")
        self.rows(picker, 3)
        self.kitty.close_window(alpha)
        self.assertTrue(wait_until(lambda: alpha not in self.kitty.window_ids()), "alpha's window stayed open")
        self.assertEnterShowsError(picker, f"window {alpha} is gone")

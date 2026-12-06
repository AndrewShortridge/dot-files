"""Sidebar focus: the dock becomes focusable and focused, then unfocusable with focus handed back."""

from __future__ import annotations

import contextlib
import io
import unittest
from typing import cast

from kitty_workspaces import dock_focus
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.fakes import ACTIVE_WINDOW_ID, FakeBoss, FakeWindowList, boss_with_dock, dock_group

SIDEBAR_ID = 7


class FocusTest(unittest.TestCase):
    def test_makes_the_dock_focusable_and_focuses_it_in_its_os_window(self) -> None:
        boss = boss_with_dock(SIDEBAR_ID)
        dock_focus.focus(boss, SIDEBAR_ID)
        self.assertTrue(dock_group(boss, SIDEBAR_ID).dock.focusable)
        self.assertIs(boss.active_window, boss.window_id_map[SIDEBAR_ID])
        self.assertEqual(boss.switched_os_window, [True])

    def test_keeps_the_rest_of_the_dock_spec(self) -> None:
        boss = boss_with_dock(SIDEBAR_ID)
        before = dock_group(boss, SIDEBAR_ID).dock
        dock_focus.focus(boss, SIDEBAR_ID)
        self.assertEqual(dock_group(boss, SIDEBAR_ID).dock, before._replace(focusable=True))


class ReleaseTest(unittest.TestCase):
    def test_makes_the_focused_dock_unfocusable_and_returns_focus(self) -> None:
        boss = boss_with_dock(SIDEBAR_ID)
        dock_focus.focus(boss, SIDEBAR_ID)
        dock_focus.release(boss, SIDEBAR_ID)
        self.assertFalse(dock_group(boss, SIDEBAR_ID).dock.focusable)
        self.assertEqual(boss.window_id_map[SIDEBAR_ID].tab.windows.previous_group_activations, 1)

    def test_leaves_focus_alone_when_the_dock_does_not_have_it(self) -> None:
        boss = boss_with_dock(SIDEBAR_ID)
        dock_focus.focus(boss, SIDEBAR_ID)
        boss.active_window = boss.window_id_map[ACTIVE_WINDOW_ID]  # the user clicked into another window
        dock_focus.release(boss, SIDEBAR_ID)
        self.assertFalse(dock_group(boss, SIDEBAR_ID).dock.focusable)
        self.assertEqual(boss.window_id_map[SIDEBAR_ID].tab.windows.previous_group_activations, 0)


class InternalsChangedTest(unittest.TestCase):
    def assert_fails_loudly(self, boss: FakeBoss, reason: str) -> None:
        for use in (dock_focus.focus, dock_focus.release):
            with self.subTest(use=use.__name__):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr), self.assertRaises(KittyInternalsChanged) as raised:
                    use(boss, SIDEBAR_ID)
                self.assertIn(reason, str(raised.exception))
                self.assertIn("kitty's dock internals changed", stderr.getvalue())

    def test_a_missing_kitty_attribute_is_reported(self) -> None:
        boss = boss_with_dock(SIDEBAR_ID)
        boss.window_id_map[SIDEBAR_ID].tab.windows = cast("FakeWindowList", object())
        self.assert_fails_loudly(boss, "dock_for_window_id")

    def test_a_window_kitty_no_longer_reports_as_a_dock_is_reported(self) -> None:
        boss = boss_with_dock(SIDEBAR_ID)
        boss.window_id_map[SIDEBAR_ID].tab.windows.docks.clear()
        self.assert_fails_loudly(boss, f"window {SIDEBAR_ID}")


if __name__ == "__main__":
    unittest.main()

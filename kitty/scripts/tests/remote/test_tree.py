"""The `ls` tree reads every caller shares: the OS window kitty acts on, a tab's docks, every window."""

from __future__ import annotations

import json
import unittest

from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import dock_window_ids, focused_os_window, parse_tree, windows


class FocusedOSWindowTest(unittest.TestCase):
    def test_is_the_focused_os_window_else_the_last_focused_one(self) -> None:
        last, focused, other = os_window(1, last_focused=True), os_window(2, focused=True), os_window(3)
        self.assertEqual(focused_os_window([last, focused, other]), focused)
        self.assertEqual(focused_os_window([other, last]), last)

    def test_is_none_when_no_os_window_was_ever_focused(self) -> None:
        self.assertIsNone(focused_os_window([os_window(1)]))
        self.assertIsNone(focused_os_window([]))


class TabAndWindowsTest(unittest.TestCase):
    def test_dock_window_ids_are_the_windows_of_dock_groups(self) -> None:
        self.assertEqual(dock_window_ids(tab(1, window(1), window(2), docks=(window(3), window(4)))), {3, 4})
        self.assertEqual(dock_window_ids(tab(1, window(1))), set())

    def test_windows_lists_every_window_of_every_tab_docks_included(self) -> None:
        tree = [os_window(1, tab(1, window(1), docks=(window(2),)), tab(2, window(3))), os_window(2, tab(3, window(4)))]
        self.assertEqual([w["id"] for w in windows(tree)], [1, 2, 3, 4])

    def test_parse_tree_reads_kittys_json_document(self) -> None:
        tree = [os_window(1, tab(1, window(1, "a", active=True), active=True), focused=True)]
        self.assertEqual(parse_tree(json.dumps(tree, indent=2)), tree)


if __name__ == "__main__":
    unittest.main()

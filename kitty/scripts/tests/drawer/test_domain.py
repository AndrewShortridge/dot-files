"""Drawer group validation."""

from __future__ import annotations

import unittest

from kitty_drawer.domain import GLOBAL_GROUP, DrawerGroup

UNSAFE_GROUPS = ("", "a b", "../x", "ws/1", "a:b", "naïve", "a" * 65)


class DrawerGroupTest(unittest.TestCase):
    def test_accepts_the_safe_alphabet_up_to_64_characters(self) -> None:
        for name in ("drawer", "ws.1_a-B", "0", "a" * 64):
            with self.subTest(name=name):
                self.assertEqual(DrawerGroup(name).name, name)

    def test_rejects_unsafe_or_overlong_names(self) -> None:
        for name in UNSAFE_GROUPS:
            with self.subTest(name=name), self.assertRaises(ValueError):
                DrawerGroup(name)

    def test_the_global_drawer_group_is_drawer(self) -> None:
        self.assertEqual(GLOBAL_GROUP, DrawerGroup("drawer"))


if __name__ == "__main__":
    unittest.main()

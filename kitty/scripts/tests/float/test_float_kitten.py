"""The float kitten: what kitty's error window shows when the float cannot open."""

from __future__ import annotations

import sys
import unittest
from dataclasses import dataclass, field
from unittest import mock

import which_key_float
from kitty_float.host import KittyWindow


@dataclass
class Boss:
    window_id_map: dict[int, KittyWindow] = field(default_factory=dict[int, KittyWindow])
    errors: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])

    def show_error(self, title: str, msg: str) -> None:
        self.errors.append((title, msg))

    def mark_window_for_close(self, q: KittyWindow) -> None: ...


class FloatKittenTest(unittest.TestCase):
    def test_is_a_no_ui_kitten(self) -> None:
        self.assertIs(getattr(which_key_float.handle_result, "no_ui", False), True)

    def test_a_missing_kitty_internal_shows_as_its_message(self) -> None:
        boss = Boss()
        with mock.patch.dict(sys.modules):  # outside kitty: no kitty.launch
            which_key_float.handle_result(["which_key_float.py", "program"], None, 1, boss)
        ((title, message),) = boss.errors
        self.assertEqual(title, "which-key float failed")
        self.assertRegex(message, r"^kitty has no `kitty\.launch`")
        self.assertNotIn("Traceback", message)

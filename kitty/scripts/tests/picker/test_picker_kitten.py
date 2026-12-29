"""The Picker kitten: what kitty's error window shows when the Picker cannot open."""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import picker_kitten
from float_fakes import ActionRunningBoss, FakeBoss
from kitty_float.host import KittyInternalsMissing


class PickerKittenTest(unittest.TestCase):
    def test_is_a_no_ui_kitten(self) -> None:
        self.assertIs(getattr(picker_kitten.handle_result, "no_ui", False), True)

    def test_an_unknown_picker_source_shows_the_usage(self) -> None:
        boss = ActionRunningBoss({})
        picker_kitten.handle_result(["picker_kitten.py", "nonsense"], None, 1, boss)
        ((title, message),) = boss.errors
        self.assertEqual(title, "Picker failed")
        self.assertIn("usage: picker_kitten.py commands", message)

    def test_a_boss_that_cannot_run_actions_is_named(self) -> None:
        boss = FakeBoss({})
        picker_kitten.handle_result(["picker_kitten.py", "commands"], None, 1, boss)  # pyright: ignore[reportArgumentType] -- the point: no combine
        ((_, message),) = boss.errors
        self.assertRegex(message, r"^kitty has no `Boss\.combine`, which the Pickers \(scripts/pickers\) relies on$")

    def test_a_missing_kitty_internal_shows_as_its_message(self) -> None:
        boss = ActionRunningBoss({})
        with mock.patch.dict(sys.modules):  # outside kitty: no kitty.launch
            picker_kitten.handle_result(["picker_kitten.py", "commands"], None, 1, boss)
        ((_, message),) = boss.errors
        self.assertRegex(message, r"^kitty has no `kitty\.launch`")
        self.assertNotIn("Traceback", message)

    def test_anything_else_raised_while_opening_shows_its_traceback(self) -> None:
        """An open in another float's place raises here too: in the key's own call, once that float handed back."""
        boss = ActionRunningBoss({})

        def fail(*_args: object) -> None:
            raise RuntimeError("the launcher failed")

        launcher = SimpleNamespace(KittyInternalsMissing=KittyInternalsMissing, open_in_kitty=fail)
        with mock.patch.object(picker_kitten, "current_app", return_value=launcher):
            picker_kitten.handle_result(["picker_kitten.py", "commands"], None, 1, boss)
        ((title, message),) = boss.errors
        self.assertEqual(title, "Picker failed")
        self.assertIn("Traceback", message)
        self.assertIn("the launcher failed", message)

    def test_a_warm_up_without_a_kitty_internal_shows_its_message_under_its_own_title(self) -> None:
        boss = ActionRunningBoss({})
        with mock.patch.dict(sys.modules):  # outside kitty: no kitty.launch
            picker_kitten.warm_up(boss)
        self.assertEqual(len(boss.errors), 1, boss.errors)
        ((title, message),) = boss.errors
        self.assertEqual(title, "Command palette warm-up failed")
        self.assertRegex(message, r"^kitty has no `kitty\.launch`")


if __name__ == "__main__":
    unittest.main()

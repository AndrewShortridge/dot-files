"""kitty reads every key name the Chord spec uses: the Leader chord's mode, built from the whole Chord spec, the keys
that end a chord and this checkout's kitty.conf's root shortcuts by kitty's real parser, and each chord key's
character typed on a US keyboard, matched by kitty's real matcher, never by a root shortcut's copy. Then kitty's real
key dispatch, the mode on top of its stack: each key that ends a chord (the Leader key is a kitty.conf shortcut
too), a chord key bound only below the root, a typo, a bare modifier, kitty shortcuts and a multi-key kitty shortcut.

Runs mode_keys_driver.py under kitty's own interpreter (`kitty +launch`): no window opens and no running kitty is
touched. Skipped when kitty is not on PATH.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Final, cast

from leader_chord_fakes import ENDING_KEYS

if TYPE_CHECKING:  # the driver itself runs only under kitty's interpreter
    from mode_keys_driver import Dispatched, ModeKeysReport

KITTY: Final = shutil.which("kitty")
DRIVER: Final = Path(__file__).with_name("mode_keys_driver.py")
NAMED: Final = {"shift+h": "H", "slash": "/", "shift+slash": "?", "bar": "|"}
"""The shifted and named keys the PRD lists, each with the character typed for it (`|` is shift+\\)."""


@cache
def driver_report() -> ModeKeysReport:
    """The driver's report, run once under kitty's interpreter for the whole module."""
    assert KITTY is not None
    done = subprocess.run([KITTY, "+launch", str(DRIVER)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(f"the driver failed under kitty:\n{done.stderr}")
    return cast("ModeKeysReport", json.loads(done.stdout))


@unittest.skipUnless(KITTY, "needs kitty on PATH: the driver runs under kitty's interpreter")
class DriverTestCase(unittest.TestCase):
    report: ModeKeysReport

    @classmethod
    def setUpClass(cls) -> None:
        cls.report = driver_report()


class ChordSpecKeysTest(DriverTestCase):
    def test_kitty_reads_every_chord_key_and_ending_key_as_its_own_key(self) -> None:
        self.assertIsNone(self.report["error"])
        self.assertEqual(self.report["mode_keys"], len(self.report["names"]) + len(self.report["ending_keys"]))

    def test_each_chord_keys_character_typed_on_a_us_keyboard_hits_that_key(self) -> None:
        missed = {name: typed for name, typed in self.report["typed"].items() if typed[1] != name}
        self.assertEqual(missed, {})
        self.assertEqual(set(self.report["typed"]), set(self.report["names"]))

    def test_the_shifted_and_named_keys_are_among_them(self) -> None:
        for name, character in NAMED.items():
            with self.subTest(name=name):
                self.assertEqual(self.report["typed"][name], [character, name])


class ModeDispatchTest(DriverTestCase):
    """What kitty's real key dispatch does with each kind of key, the mode on top of its stack."""

    def dispatched(self, label: str) -> Dispatched:
        return self.report["dispatched"][label]

    def assertHandedBack(self, label: str) -> None:
        dispatched = self.dispatched(label)
        self.assertEqual(
            (dispatched["consumed"], dispatched["handed_back"], dispatched["mode_on_stack"], dispatched["bells"]),
            (True, [dispatched["key"]], True, 0),
        )

    def assertDropped(self, label: str, bells: int) -> None:
        """kitty's dispatch consumed the key `label`, handed nothing back, left the mode on its stack and rang `bells`."""
        dispatched = self.dispatched(label)
        self.assertEqual(
            (dispatched["consumed"], dispatched["handed_back"], dispatched["mode_on_stack"], dispatched["bells"]),
            (True, [], True, bells),
        )

    def test_each_key_that_ends_a_chord_is_handed_back_under_its_own_name(self) -> None:
        self.assertEqual(self.report["ending_keys"], list(ENDING_KEYS))
        for name in self.report["ending_keys"]:
            with self.subTest(name=name):
                self.assertHandedBack(name)

    def test_a_chord_key_bound_only_below_the_root_is_handed_back(self) -> None:
        self.assertHandedBack("chord key below the root only")

    def test_a_text_key_the_chord_spec_does_not_use_is_dropped_silently_and_the_mode_stays(self) -> None:
        self.assertDropped("unused text key", 0)

    def test_with_the_popup_showing_a_key_the_mode_does_not_hold_rings_one_bell_text_or_none_and_the_mode_stays(
        self,
    ) -> None:
        # kitty's rule rings for Up too, a key with no text (issue 26's Comments).
        for label in ("unused text key, the popup showing", "up, the popup showing"):
            with self.subTest(label=label):
                self.assertDropped(label, 1)

    def test_a_bare_modifier_goes_on_to_the_window_and_the_mode_stays(self) -> None:
        for label in ("left_shift", "left_control"):
            with self.subTest(label=label):
                dispatched = self.dispatched(label)
                self.assertEqual(
                    (dispatched["consumed"], dispatched["handed_back"], dispatched["mode_on_stack"]), (False, [], True)
                )


class RootShortcutCopyTest(DriverTestCase):
    """The mode's copy of kitty.conf's root shortcuts, through kitty's real key dispatch: what reaches the launcher
    (the driver stands in for it, so the mode stays on kitty's stack once a copy has run)."""

    def dispatched(self, label: str) -> Dispatched:
        return self.report["dispatched"][label]

    def test_each_root_shortcut_is_copied_handing_back_its_own_action_on_its_own_keys_and_map_options(self) -> None:
        self.assertGreater(self.report["root_shortcut_copies"], 0)
        self.assertEqual(self.report["copies_changed"], [])

    def test_a_new_tab_and_a_pane_navigation_shortcut_are_handed_back_with_the_action_kitty_would_run(self) -> None:
        # kitty.conf's ctrl+shift+t overrides kitty's own `new_tab`: the copy keeps the last definition winning.
        for key, action in (("ctrl+shift+t", "new_tab_with_cwd"), ("alt+h", "neighboring_window left")):
            with self.subTest(key=key):
                dispatched = self.dispatched(key)
                self.assertEqual(
                    (dispatched["consumed"], dispatched["handed_back"], dispatched["bells"]),
                    (True, [f"shortcut {action}"], 0),
                )

    def test_a_multi_key_shortcut_is_handed_back_once_its_last_key_is_typed(self) -> None:
        action = self.report["multi_key"]
        if action is None:
            self.skipTest("kitty.conf has no multi-key shortcut")
        whole, first = self.dispatched("multi-key shortcut"), self.dispatched("multi-key shortcut's first key")
        self.assertEqual(
            (whole["consumed"], whole["handed_back"], whole["stack"]),
            (True, [f"shortcut {action}"], ["leader_chord_test"]),
        )
        # kitty walks the shortcut itself, in its own mode over the Leader chord's: the chord is still pending.
        self.assertEqual(
            (first["consumed"], first["handed_back"], first["stack"]), (True, [], ["leader_chord_test", "__sequence__"])
        )

    def test_the_launcher_ending_the_chord_part_way_through_a_multi_key_shortcut_takes_kittys_sequence_mode_off_too(
        self,
    ) -> None:
        if self.report["multi_key"] is None:
            self.skipTest("kitty.conf has no multi-key shortcut")
        self.assertEqual(self.dispatched("multi-key shortcut's first key")["stack_once_taken_off"], [])

    def test_the_launcher_ending_the_chord_after_any_key_leaves_kittys_stack_empty(self) -> None:
        for label, dispatched in self.report["dispatched"].items():
            with self.subTest(label=label):
                self.assertEqual(dispatched["stack_once_taken_off"], [])

    def test_a_key_completing_no_multi_key_shortcut_goes_on_to_the_program_with_the_chord_still_pending(self) -> None:
        if self.report["multi_key"] is None:
            self.skipTest("kitty.conf has no multi-key shortcut")
        unfinished = self.dispatched("multi-key shortcut's first key, then a key that completes nothing")
        self.assertEqual(
            (unfinished["consumed"], unfinished["handed_back"], unfinished["stack"]),
            (False, [], ["leader_chord_test"]),
        )


if __name__ == "__main__":
    unittest.main()

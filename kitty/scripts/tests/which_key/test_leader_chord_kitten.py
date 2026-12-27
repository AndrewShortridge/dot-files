"""The Leader chord kitten, as kitty calls it: the press and the keys and kitty shortcuts after it, and what kitty's
error window shows when a kitty internal is missing or changed. kitty's kitty.options.utils is a fake
(leader_chord_fakes); the Chord spec is this checkout's."""

from __future__ import annotations

import itertools
import os
import shlex
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, NamedTuple
from unittest import mock

import leader_chord_kitten
from float_fakes import ActionRunningBoss, FakeBordersModule, FakeTab, FakeWindow
from kitty_float.host import KittyInternalsMissing
from leader_chord import kitten_arguments, launcher
from leader_chord.trace import TRACE_LOG
from leader_chord_fakes import (
    CLOCKS,
    ENDING_KEYS,
    REPO,
    TARGET_ID,
    ChordBoss,
    FakeKeyMapOptions,
    FakeMode,
    kitty_options_utils,
)

KITTEN: Final = str(REPO / "scripts" / "leader_chord_kitten.py")
"""The kitten's path as the map writes it."""
TITLE: Final = "Leader chord failed"
MODE_NAME: Final = "leader_chord"
MISSING: Final = "which the Leader chord's launcher (scripts/leader_chord) relies on"
USAGE: Final = "usage: leader_chord_kitten.py [key KEY_NAME | shortcut ENCODED_ACTION]"


@dataclass(frozen=True)
class OtherKeyDefinition:
    """A KeyDefinition whose parameters changed."""

    trigger: object = None
    definition: str = ""


@dataclass(frozen=True)
class KeyDefinitionWithoutShiftedFallback:
    """A KeyDefinition that no longer matches a shifted key's shifted character by default."""

    is_sequence: bool = False
    trigger: object = None
    rest: tuple[object, ...] = ()
    definition: str = ""
    options: FakeKeyMapOptions = FakeKeyMapOptions(allow_fallback=())


class KeyWithoutIsNative(NamedTuple):
    mods: int
    key: int


def parse_shortcut_without_is_native(name: str) -> KeyWithoutIsNative:
    return KeyWithoutIsNative(0, ord(name[-1]))


class KittenTestCase(unittest.TestCase):
    """A fake kitty whose mode's definitions run this kitten as kitty runs it."""

    def setUp(self) -> None:
        self.target = FakeWindow(TARGET_ID, FakeTab(FakeBordersModule()))
        """The Target window: the window kitty hands the press."""
        self.boss = ChordBoss({TARGET_ID: self.target})
        self.boss.mappings.run = self.run_kitten

    def run_kitten(self, definition: str) -> None:
        """kitty running a mode's `kitten <path> <args>` definition: each word of the arguments has `~` and `$VAR`
        expanded, as kitty.conf.utils.to_cmdline does."""
        kitten, *args = (os.path.expandvars(os.path.expanduser(word)) for word in shlex.split(definition))
        self.assertEqual(kitten, "kitten")
        leader_chord_kitten.handle_result(args, None, TARGET_ID, self.boss)

    def press(self) -> None:
        leader_chord_kitten.handle_result([KITTEN], None, TARGET_ID, self.boss)

    def assertShows(self, message: str) -> None:
        self.assertEqual(self.boss.errors, [(TITLE, message)])


class LeaderChordKittenTest(KittenTestCase):
    def test_is_a_no_ui_kitten(self) -> None:
        self.assertIs(getattr(leader_chord_kitten.handle_result, "no_ui", False), True)

    def test_other_arguments_show_the_usage(self) -> None:
        leader_chord_kitten.handle_result([KITTEN, "nonsense"], None, TARGET_ID, self.boss)

        self.assertShows(f"{USAGE}\ngot: nonsense")

    def test_outside_kitty_the_missing_module_shows_as_its_message_and_nothing_is_pushed(self) -> None:
        with mock.patch.dict(sys.modules):  # outside kitty: no kitty.options.utils
            self.press()

        self.assertShows(f"kitty has no `kitty.options.utils`, {MISSING}")
        self.assertEqual(self.boss.mappings.keyboard_mode_stack, [])

    def test_each_missing_or_changed_mode_internal_is_named_and_nothing_is_pushed(self) -> None:
        cases: tuple[tuple[str, dict[str, object]], ...] = (
            ("kitty.options.utils.KeyboardMode", {"KeyboardMode": None}),
            ("kitty.options.utils.KeyDefinition", {"KeyDefinition": None}),
            ("kitty.options.utils.parse_shortcut", {"parse_shortcut": None}),
            ("kitty.options.utils.KeyFallbackType", {"KeyFallbackType": None}),
            ("kitty.options.utils.OnUnknown", {"OnUnknown": None}),
            ("kitty.options.utils.OnUnknown('ignore')", {"OnUnknown": Literal["beep", "end"]}),
            ("kitty.options.utils.OnUnknown('beep')", {"OnUnknown": Literal["ignore", "end"]}),
            (
                "kitty.options.utils.KeyDefinition(is_sequence, trigger, rest, definition, options)",
                {"KeyDefinition": OtherKeyDefinition},
            ),
            (
                "kitty.options.utils.KeyDefinition().options.allow_fallback(KeyFallbackType.shifted)",
                {"KeyDefinition": KeyDefinitionWithoutShiftedFallback},
            ),
            (
                "kitty.fast_data_types.SingleKey.is_native",
                {"parse_shortcut": parse_shortcut_without_is_native},
            ),
        )
        for name, changed in cases:
            with self.subTest(name=name):
                self.boss.errors.clear()
                with mock.patch.dict(sys.modules, kitty_options_utils(**changed)):
                    self.press()

                self.assertShows(f"kitty has no `{name}`, {MISSING}")
                self.assertEqual(self.boss.mappings.keyboard_mode_stack, [])

    def test_a_boss_without_a_mode_stack_is_named(self) -> None:
        boss = ActionRunningBoss({})
        with mock.patch.dict(sys.modules, kitty_options_utils()):
            leader_chord_kitten.handle_result([KITTEN], None, TARGET_ID, boss)

        self.assertEqual(boss.errors, [(TITLE, f"kitty has no `Boss.mappings`, {MISSING}")])

    def test_a_chord_spec_root_leaf_typed_after_the_press_runs_against_the_target_window(self) -> None:
        with mock.patch.dict(sys.modules, kitty_options_utils()):
            self.press()
            self.assertEqual(len(self.boss.mappings.keyboard_mode_stack), 1)
            consumed = self.boss.mappings.dispatch_possible_special_key("c")

        self.assertTrue(consumed)

        self.assertEqual(self.boss.ran, [("close_window", self.target)])
        self.assertEqual((self.boss.errors, self.boss.mappings.keyboard_mode_stack), ([], []))

    def test_each_key_that_ends_the_chord_ends_it_through_the_kitten_with_nothing_run(self) -> None:
        for key in ENDING_KEYS:
            with self.subTest(key=key), mock.patch.dict(sys.modules, kitty_options_utils()):
                self.press()
                self.assertEqual(len(self.boss.mappings.keyboard_mode_stack), 1)

                consumed = self.boss.mappings.dispatch_possible_special_key(key)

                self.assertTrue(consumed)
                self.assertEqual(
                    (self.boss.ran, self.boss.errors, self.boss.mappings.keyboard_mode_stack), ([], [], [])
                )

    def test_a_key_or_shortcut_whose_launcher_fails_to_load_still_ends_the_mode_and_runs_nothing(self) -> None:
        encoded = kitten_arguments.shortcut_action(KITTEN, "new_tab").split()[-1]
        for args in (["key", "c"], ["shortcut", encoded]):
            with self.subTest(args=args):
                self.boss.mappings.keyboard_mode_stack.append(FakeMode(MODE_NAME))
                with mock.patch.object(leader_chord_kitten, "current_app", return_value=None):
                    leader_chord_kitten.handle_result([KITTEN, *args], None, TARGET_ID, self.boss)

                self.assertEqual((self.boss.ran, self.boss.mappings.keyboard_mode_stack), ([], []))

    def test_a_failure_past_the_launchers_own_guard_still_ends_the_mode_and_is_raised_to_kitty(self) -> None:
        self.boss.mappings.keyboard_mode_stack.append(FakeMode(MODE_NAME))
        with (
            mock.patch.object(launcher.LeaderChordKitten, "call", side_effect=RuntimeError("broken on purpose")),
            mock.patch.object(leader_chord_kitten, "current_app", return_value=launcher),
            self.assertRaisesRegex(RuntimeError, "broken on purpose"),  # kitty's Boss.combine shows it
        ):
            leader_chord_kitten.handle_result([KITTEN, "key", "c"], None, TARGET_ID, self.boss)

        self.assertEqual(self.boss.mappings.keyboard_mode_stack, [])

    def test_a_key_whose_launcher_raises_still_ends_the_mode(self) -> None:
        for error in (RuntimeError("broken on purpose"), KittyInternalsMissing("Boss.broken_on_purpose")):
            boss = ChordBoss({})
            boss.mappings.keyboard_mode_stack.append(FakeMode(MODE_NAME))
            with (
                self.subTest(error=type(error).__name__),
                mock.patch.object(launcher, "key_in_kitty", side_effect=error),
                mock.patch.object(leader_chord_kitten, "current_app", return_value=launcher),
            ):
                leader_chord_kitten.handle_result([KITTEN, "key", "escape"], None, TARGET_ID, boss)

                self.assertEqual(boss.mappings.keyboard_mode_stack, [])
                self.assertEqual([title for title, _ in boss.errors], [TITLE])
                self.assertIn(str(error), boss.errors[0][1])


class KittyShortcutKittenTest(KittenTestCase):
    """A kitty root shortcut the mode matched, handed back through the kitten as kitty hands a kitten its arguments."""

    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch.dict(sys.modules, kitty_options_utils()))

    def test_a_kitty_shortcut_mid_chord_ends_the_chord_and_runs_its_action_unchanged(self) -> None:
        # `~`, `$HOME`, quotes and a combine: kitty would expand the first two in a kitten's shell-quoted argument.
        action = "combine : launch --cwd=~ sh -c 'echo \"$HOME\"' : next_layout"
        self.boss.mappings.map("ctrl+t", action)
        self.press()

        consumed = self.boss.mappings.dispatch_possible_special_key("ctrl+t")

        self.assertTrue(consumed)
        self.assertEqual(self.boss.ran, [(action, self.target)])
        self.assertEqual((self.boss.errors, self.boss.mappings.keyboard_mode_stack), ([], []))

    def test_a_boss_without_kittys_root_shortcuts_is_named_and_nothing_is_pushed(self) -> None:
        self.boss.mappings.keyboard_modes = {}

        self.press()

        self.assertShows(f"kitty has no `Boss.mappings.keyboard_modes['']`, {MISSING}")
        self.assertEqual(self.boss.mappings.keyboard_mode_stack, [])

    def test_an_action_not_base64url_encoded_shows_the_usage_ends_the_mode_and_runs_nothing(self) -> None:
        # its padding wrong; not UTF-8 once decoded; a character outside base64url, which a lax decoder drops ("abc")
        for encoded in ("abc", "_w==", "YW!Jj"):
            with self.subTest(encoded=encoded):
                self.boss.errors.clear()
                self.boss.mappings.keyboard_mode_stack.append(FakeMode(MODE_NAME))

                leader_chord_kitten.handle_result([KITTEN, "shortcut", encoded], None, TARGET_ID, self.boss)

                self.assertShows(f"{USAGE}\nnot base64url-encoded: {encoded}")
                self.assertEqual((self.boss.ran, self.boss.mappings.keyboard_mode_stack), ([], []))


class KittenTraceTest(KittenTestCase):
    """The chord's trace through the kitten as kitty calls it, kitty's $XDG_RUNTIME_DIR a scratch directory."""

    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch.dict(sys.modules, kitty_options_utils()))
        self.runtime_dir = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-trace-")))
        self.enterContext(mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.runtime_dir)}))
        self.boss.mappings.map("ctrl+t", "new_tab")

    def chord(self, *keys: str) -> None:
        """A press, then `keys`."""
        self.press()
        for key in keys:
            self.assertTrue(self.boss.mappings.dispatch_possible_special_key(key), key)

    def chords(self) -> None:
        """A root leaf, Esc, a prefix and its leaf, and a kitty shortcut, each typed after a press."""
        for keys in (("c",), ("escape",), ("g", "o"), ("ctrl+t",)):
            self.chord(*keys)

    def test_with_the_trace_off_no_clock_is_read_and_no_trace_log_written(self) -> None:
        os.environ.pop("KITTY_PICKER_TRACE", None)
        for clock in CLOCKS:
            self.enterContext(
                mock.patch(f"time.{clock}", side_effect=AssertionError(f"time.{clock} read with the trace off"))
            )

        self.chords()

        self.assertEqual(len(self.boss.ran), 3)
        self.assertEqual((self.boss.errors, self.boss.mappings.keyboard_mode_stack), ([], []))
        self.assertEqual(list(self.runtime_dir.iterdir()), [])

    def test_with_the_trace_off_a_press_that_ends_a_held_chord_or_fails_reads_no_clock(self) -> None:
        os.environ.pop("KITTY_PICKER_TRACE", None)
        for clock in CLOCKS:
            self.enterContext(
                mock.patch(f"time.{clock}", side_effect=AssertionError(f"time.{clock} read with the trace off"))
            )
        self.press()
        self.press()  # by remote control, the chord's mode still on kitty's stack: the press takes it off
        self.boss.mappings.pop_keyboard_mode_if_is(MODE_NAME)  # something else takes the mode off
        self.press()  # the held chord's mode already gone
        self.assertTrue(self.boss.mappings.dispatch_possible_special_key("escape"))
        leader_chord_kitten.handle_result([KITTEN], None, 0, self.boss)  # a press over no window: pushes nothing
        boss = ActionRunningBoss({})  # no mode stack: the press raises
        leader_chord_kitten.handle_result([KITTEN], None, TARGET_ID, boss)

        self.assertEqual(boss.errors, [(TITLE, f"kitty has no `Boss.mappings`, {MISSING}")])
        self.assertEqual((self.boss.errors, self.boss.mappings.keyboard_mode_stack), ([], []))
        self.assertEqual(list(self.runtime_dir.iterdir()), [])

    def test_only_1_turns_the_trace_on(self) -> None:
        for clock in CLOCKS:
            self.enterContext(mock.patch(f"time.{clock}", side_effect=AssertionError(f"time.{clock} read")))
        for switch in ("", "0", "true", "yes"):
            with self.subTest(switch=switch):
                os.environ["KITTY_PICKER_TRACE"] = switch
                self.chords()
                self.assertEqual(list(self.runtime_dir.iterdir()), [])
        self.assertEqual(self.boss.errors, [])

    def test_the_switch_flipped_in_a_running_kitty_traces_only_the_chords_pressed_while_it_is_on(self) -> None:
        ticks = itertools.count(1_000_000, 1_000_000)
        real = {clock: getattr(time, clock) for clock in CLOCKS}

        def guarded(clock: str) -> Callable[[], float]:
            def read() -> float:
                if os.environ.get("KITTY_PICKER_TRACE") != "1":
                    raise AssertionError(f"time.{clock} read with the trace off")
                return next(ticks) if clock == "monotonic_ns" else real[clock]()

            return read

        for clock in CLOCKS:
            self.enterContext(mock.patch(f"time.{clock}", side_effect=guarded(clock)))

        os.environ.pop("KITTY_PICKER_TRACE", None)
        self.chord("c")
        os.environ["KITTY_PICKER_TRACE"] = "1"
        self.chord("g", "o")
        os.environ.pop("KITTY_PICKER_TRACE", None)
        self.chord("escape")

        self.assertEqual((self.boss.errors, len(self.boss.ran)), ([], 2))
        self.assertEqual(
            (self.runtime_dir / TRACE_LOG).read_text().splitlines(),
            [
                '{"start_ns":1000000,"press":true,"keys":[{"key":"g","us":1000},{"key":"o","us":2000}],"end_us":3000,'
                '"end":"ran"}'
            ],
        )

    def test_with_the_trace_on_each_chord_appends_its_line_to_the_runtime_dir(self) -> None:
        os.environ["KITTY_PICKER_TRACE"] = "1"
        self.enterContext(mock.patch("time.monotonic_ns", side_effect=itertools.count(1_000_000, 1_000_000)))

        self.chords()

        self.assertEqual(self.boss.errors, [])
        self.assertEqual(list(self.runtime_dir.iterdir()), [self.runtime_dir / TRACE_LOG])
        self.assertEqual(
            (self.runtime_dir / TRACE_LOG).read_text().splitlines(),
            [
                '{"start_ns":1000000,"press":true,"keys":[{"key":"c","us":1000}],"end_us":2000,"end":"ran"}',
                '{"start_ns":4000000,"press":true,"keys":[{"key":"escape","us":1000}],"end_us":2000,"end":"cancelled"}',
                '{"start_ns":7000000,"press":true,"keys":[{"key":"g","us":1000},{"key":"o","us":2000}],"end_us":3000,'
                '"end":"ran"}',
                '{"start_ns":11000000,"press":true,"keys":[{"shortcut":"new_tab","us":1000}],"end_us":2000,'
                '"end":"cancelled"}',
            ],
        )


if __name__ == "__main__":
    unittest.main()

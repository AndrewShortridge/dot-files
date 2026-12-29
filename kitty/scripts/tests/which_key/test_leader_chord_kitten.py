"""The Leader chord kitten, as kitty calls it: the press and the keys and kitty shortcuts after it, and what kitty's
error window shows when a kitty internal is missing or changed. kitty's kitty.options.utils is a fake
(leader_chord_fakes); the Chord spec is this checkout's."""

from __future__ import annotations

import itertools
import os
import runpy
import shlex
import sys
import tempfile
import time
import tokenize
import unittest
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Final, Literal, NamedTuple, cast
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
    FakeTimers,
    chord_spec_file,
    edit_chord_spec,
    fast_data_types,
    kitty_options_utils,
    scratch_kitten,
)

KITTEN: Final = str(REPO / "scripts" / "leader_chord_kitten.py")
"""The kitten's path as the map writes it."""
TITLE: Final = "Leader chord failed"
WARM_UP_TITLE: Final = "Leader chord warm-up failed"
PALETTE_WARM_UP_TITLE: Final = "Command palette warm-up failed"
MISSING: Final = "which the Leader chord's launcher (scripts/leader_chord) relies on"
USAGE: Final = "usage: leader_chord_kitten.py [key KEY_NAME | shortcut ENCODED_ACTION]"
KITTEN_TOKEN_BUDGET: Final = 260
"""The kitten's tokens at 617a19e, before issue 05 (comments, line breaks and indents left out; a docstring is one).
kitty compiles the kitten afresh on every key (kittens/runner.py:59-63), twice per fast chord, at a cost that follows
its tokens, not its bytes: on kitty 0.51.1's Python 3.14.10, 0.26 ms at 260 tokens; issue 05's 347 tokens cost
0.37 ms, +0.22 ms per chord (which-key zero wait, issue 07). Raise it only with a bench showing the cost."""
UNCOUNTED_TOKENS: Final = frozenset(
    {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER}
)
"""The tokens KITTEN_TOKEN_BUDGET leaves out, which cost nothing to compile."""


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
                self.boss.mappings.keyboard_mode_stack.append(FakeMode(leader_chord_kitten.MODE_NAME))
                with mock.patch.object(leader_chord_kitten, "current_app", return_value=None):
                    leader_chord_kitten.handle_result([KITTEN, *args], None, TARGET_ID, self.boss)

                self.assertEqual((self.boss.ran, self.boss.mappings.keyboard_mode_stack), ([], []))

    def test_a_failure_past_the_launchers_own_guard_still_ends_the_mode_and_is_raised_to_kitty(self) -> None:
        self.boss.mappings.keyboard_mode_stack.append(FakeMode(leader_chord_kitten.MODE_NAME))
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
            boss.mappings.keyboard_mode_stack.append(FakeMode(leader_chord_kitten.MODE_NAME))
            with (
                self.subTest(error=type(error).__name__),
                mock.patch.object(launcher, "key_in_kitty", side_effect=error),
                mock.patch.object(leader_chord_kitten, "current_app", return_value=launcher),
            ):
                leader_chord_kitten.handle_result([KITTEN, "key", "escape"], None, TARGET_ID, boss)

                self.assertEqual(boss.mappings.keyboard_mode_stack, [])
                self.assertEqual([title for title, _ in boss.errors], [TITLE])
                self.assertIn(str(error), boss.errors[0][1])


class KittenBudgetTest(unittest.TestCase):
    def test_the_kitten_kitty_compiles_on_every_key_holds_no_more_code_than_before_the_warm_up(self) -> None:
        with Path(KITTEN).open(encoding="utf-8") as kitten:
            tokens = sum(token.type not in UNCOUNTED_TOKENS for token in tokenize.generate_tokens(kitten.readline))

        self.assertLessEqual(tokens, KITTEN_TOKEN_BUDGET)


class LeaderChordKittenWarmUpTest(KittenTestCase):
    """LeaderChordKitten.warm_up, as the warm-up watcher calls it, then kitty's presses of the kitten and the keys the
    mode hands back, all reaching one launcher."""

    def setUp(self) -> None:
        super().setUp()
        self.warming = launcher.LeaderChordKitten(
            leader_chord_kitten.MODE_NAME, leader_chord_kitten.LEADER_KEY, WARM_UP_TITLE
        )
        self.pressing = launcher.LeaderChordKitten(leader_chord_kitten.MODE_NAME, leader_chord_kitten.LEADER_KEY, TITLE)
        self.enterContext(mock.patch.dict(sys.modules, kitty_options_utils()))
        self.enterContext(mock.patch.object(launcher, "LAUNCHER", launcher.Launcher()))  # one, from the warm-up on

    def run_kitten(self, definition: str) -> None:
        """kitty running the mode's `kitten <path> key <name>`, its launcher this test's."""
        _, *args = shlex.split(definition)
        self.assertTrue(self.pressing.call(self.boss, TARGET_ID, args, None))

    def test_a_warm_up_that_fails_shows_kittys_error_window_and_the_first_press_still_works(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-test-")))
        spec = chord_spec_file(scratch, [{"key": "c", "action": "close_window", "desc": "close"}]).spec
        kitten = scratch_kitten(scratch)
        working = spec.read_text()
        edit_chord_spec(spec, "raise RuntimeError('broken on purpose')")

        self.warming.warm_up(self.boss, kitten)
        stack_after_warm_up = list(self.boss.mappings.keyboard_mode_stack)
        spec.write_text(f"{working}\n# fixed\n")
        pushed = self.pressing.call(self.boss, TARGET_ID, [kitten], None)
        stack_after_press = len(self.boss.mappings.keyboard_mode_stack)
        consumed = self.boss.mappings.dispatch_possible_special_key("c")

        ((title, report),) = self.boss.errors
        self.assertEqual(title, WARM_UP_TITLE)
        self.assertIn("RuntimeError: broken on purpose", report)
        self.assertEqual(stack_after_warm_up, [])
        self.assertEqual((pushed, stack_after_press, consumed), (True, 1, True))
        self.assertEqual(self.boss.ran, [("close_window", self.target)])
        self.assertEqual(self.boss.mappings.keyboard_mode_stack, [])

    def test_a_warm_up_of_the_kitten_named_through_dot_dot_is_the_build_the_maps_path_presses(self) -> None:
        self.warming.warm_up(self.boss, f"{REPO}/scripts/../scripts/leader_chord_kitten.py")
        with mock.patch.object(launcher, "build_mode", side_effect=AssertionError("the press built the mode")):
            pushed = self.pressing.call(self.boss, TARGET_ID, [KITTEN], None)
        consumed = self.boss.mappings.dispatch_possible_special_key("c")

        self.assertEqual((pushed, consumed), (True, True))
        self.assertEqual(self.boss.ran, [("close_window", self.target)])
        self.assertEqual((self.boss.errors, self.boss.mappings.keyboard_mode_stack), ([], []))


def run_warm_up_watcher(boss: object) -> None:
    """kitty loading the warm-up watcher (runpy.run_path, kitty launch.py:609) and then running its timer, as kitty's
    next main-loop turn would. Run it inside mock.patch.dict(sys.modules): it puts a kitty.fast_data_types there (and a
    kitty, unless one is there), and what the warm-ups load stays there for the presses after it."""
    timers = FakeTimers()
    sys.modules.setdefault("kitty", ModuleType("kitty"))
    sys.modules["kitty.fast_data_types"] = fast_data_types(timers)
    watcher = runpy.run_path(str(REPO / "scripts" / "picker_warmup_watcher.py"), run_name="__kitty_watcher__")
    cast("Callable[[object, object], None]", watcher["on_load"])(boss, {})
    timers.expire()


class WarmUpWatcherTest(KittenTestCase):
    """The warm-up watcher as kitty loads it, then kitty's presses. The Command palette's warm-up runs first and fails
    in this fake kitty, which has no kitty.launch, under its own title."""

    def leader_chord_errors(self) -> list[tuple[str, str]]:
        """What kitty's error window showed under any title but the Command palette warm-up's."""
        return [error for error in self.boss.errors if error[0] != PALETTE_WARM_UP_TITLE]

    def test_outside_kitty_the_missing_module_shows_under_the_warm_ups_own_title_and_nothing_is_pushed(self) -> None:
        with mock.patch.dict(sys.modules):  # outside kitty: no kitty.options.utils
            run_warm_up_watcher(self.boss)

        self.assertEqual(
            self.leader_chord_errors(), [(WARM_UP_TITLE, f"kitty has no `kitty.options.utils`, {MISSING}")]
        )
        self.assertEqual(self.boss.mappings.keyboard_mode_stack, [])

    def test_the_first_press_after_the_warm_up_builds_no_mode_and_a_root_leaf_runs(self) -> None:
        with mock.patch.dict(sys.modules, kitty_options_utils()):
            run_warm_up_watcher(self.boss)
            stack_after_warm_up = list(self.boss.mappings.keyboard_mode_stack)
            loaded = sys.modules["leader_chord.launcher"]  # the copy the warm-up loaded, which the press reuses
            with mock.patch.object(loaded, "build_mode", side_effect=AssertionError("the press built the mode")):
                self.press()
            pressed = sys.modules["leader_chord.launcher"]  # the copy the press ran
            consumed = self.boss.mappings.dispatch_possible_special_key("c")

        self.assertIs(pressed, loaded)
        self.assertEqual(stack_after_warm_up, [])
        self.assertTrue(consumed)
        self.assertEqual(self.boss.ran, [("close_window", self.target)])
        self.assertEqual((self.leader_chord_errors(), self.boss.mappings.keyboard_mode_stack), ([], []))

    def test_a_leader_chord_kitten_that_fails_to_import_shows_under_the_warm_ups_title_and_the_palettes_still_runs(
        self,
    ) -> None:
        broken = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-test-")))
        (broken / "leader_chord_kitten.py").write_text("raise RuntimeError('broken on purpose')\n")
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", [str(broken), *sys.path]):
            del sys.modules["leader_chord_kitten"]  # this module imported the working one
            run_warm_up_watcher(self.boss)

        (palette_title, palette_report), (leader_title, leader_report) = self.boss.errors
        # The Command palette's warm-up ran first: it reached its kitty internals, which this fake kitty lacks.
        self.assertEqual(palette_title, PALETTE_WARM_UP_TITLE)
        self.assertRegex(palette_report, r"^kitty has no `kitty\.launch`")
        self.assertEqual(leader_title, WARM_UP_TITLE)
        self.assertIn("RuntimeError: broken on purpose", leader_report)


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
                self.boss.mappings.keyboard_mode_stack.append(FakeMode(leader_chord_kitten.MODE_NAME))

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
        self.boss.mappings.pop_keyboard_mode_if_is(leader_chord_kitten.MODE_NAME)  # something else takes the mode off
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

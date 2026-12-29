"""The Leader chord's launcher against a fake kitty: what a press and the keys after it push, run and leave behind,
and when the mode is built again.

Chords come from a test Chord spec, loaded by path and walked by the navigation reducer as the kitten loads them, or
from chords held in memory; the fake kitty dispatches each key against the top mode as kitty 0.51.1 does
(leader_chord_fakes). No real kitty, no real time.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import io
import itertools
import os
import sys
import tempfile
import unittest
from collections.abc import Callable, Hashable, Mapping, Sequence
from functools import partial
from operator import attrgetter
from pathlib import Path
from typing import ClassVar, Final, cast
from unittest import mock

from float_fakes import OVERLAY_ID, FakeBoss, FakeWindow
from kitty_float.host import FLOAT_MARK, GAVE_WAY_MARK, KittyInternalsMissing, KittyWindow
from leader_chord.chord_code import ChordSpecFile
from leader_chord.chords import ChordNode, Chords, ChordSource, Move
from leader_chord.launcher import Launcher
from leader_chord.mode import SEQUENCE_MODE, BuiltMode, RootShortcut, SingleKey, build_mode
from leader_chord.trace import TRACE_LOG
from leader_chord_fakes import (
    ENDING_KEYS,
    ERROR_TITLE,
    KEY_ACTION,
    MODE_INTERNALS,
    MODE_NAME,
    MS_NS,
    OTHER_ID,
    PALETTE,
    PALETTE_KIND,
    SHORTCUT_ACTION,
    TARGET_ID,
    CountingSource,
    FakeKeyDefinition,
    FakeKeyMapOptions,
    FakeMappings,
    FakeMode,
    Kitty,
    MemoryChords,
    chord_spec_file,
    edit_chord_spec,
    global_close_watcher,
    hooks,
    lines_of,
    mode_internals,
    parse_shortcut,
    picker_kitten,
    unknown_counts,
)
from leader_chord_kitten import LEADER_KEY

# The repo root on sys.path, so kittens.chord_trie imports as test_chord_trie imports it.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from kittens import chord_trie

SPEC: Final = [
    {"key": "z", "action": "close_window", "desc": "close"},
    {"key": "shift+h", "action": "move_window left", "desc": "move left"},
    {"key": "bar", "action": "launch --location=vsplit", "desc": "split"},
    {"key": "g", "group": "+go", "children": [{"key": "o", "action": "goto_tab 1", "desc": "tab 1"}]},
]
"""Root leaves, shifted and named keys among them, and one prefix whose key `o` is used nowhere else."""
MALFORMED_SPEC: Final = [
    "not-a-dict",
    {"action": "orphan", "desc": "no key"},
    {"key": "", "action": "empty_key"},
    {"key": "c", "action": "close_window", "desc": "close window"},
    {"key": "x"},
    {"key": "e", "action": "", "desc": "empty"},
    {"key": "bar", "action": "launch --location=vsplit", "desc": "split"},
    {"key": "dead", "group": "dead", "children": ["not-a-dict", {"key": "q"}]},
    {"key": "w", "group": "window", "children": [{"key": "h", "action": "neighboring_window left"}, {"key": "z"}]},
]
"""Good chords (`c`, `bar`, the prefix `w` with `h`) among every malformed shape the chord trie skips: not a dict, no
key, an empty key, neither leaf nor prefix (`x`, `z`), an empty action (`e`), a prefix with only bad children."""
MISSING: Final = "which the Leader chord's launcher (scripts/leader_chord) relies on"
LEFT_OUT: Final = "Left out of the Leader chord, every other chord runs:"
_DESC: Final = attrgetter("desc")
_WARNINGS: Final = attrgetter("warnings")
_BUILD_TRIE: Final = cast("Callable[[object], object]", chord_trie.build)
"""The chord trie's builder, imported from kittens/ in this process."""


def scratch_dir(case: unittest.TestCase) -> Path:
    """A directory removed once `case` ends."""
    return Path(case.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-test-")))


def actions(kitty: Kitty) -> list[str]:
    """The actions the launcher ran, in order."""
    return [action for action, _ in kitty.boss.ran]


class LauncherTestCase(unittest.TestCase):
    spec: ClassVar[Sequence[Mapping[str, object]]] = SPEC
    chords: Chords

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory(prefix="leader-chord-test-") as scratch:
            cls.chords = chord_spec_file(Path(scratch), cls.spec).load()

    def setUp(self) -> None:
        self.memory = MemoryChords(self.chords)
        self.source = CountingSource(self.memory)
        self.kitty = Kitty(self.source)

    def assertTypoIgnoredAndChordStillPending(self, *typed: str) -> None:
        """A press, then `typed` ignored with the chord still pending, then z runs: on top of what ran before the
        press."""
        ran = list(self.kitty.boss.ran)
        self.kitty.press()
        (mode,) = self.kitty.stack

        self.kitty.type(*typed)

        self.assertEqual(self.kitty.stack, [mode])
        self.assertEqual((self.kitty.boss.ran, self.kitty.program, self.kitty.boss.mappings.bells), (ran, [], 0))
        self.kitty.type("z", "x")
        self.assertEqual(self.kitty.boss.ran, [*ran, ("close_window", self.kitty.target)])
        self.assertEqual((self.kitty.stack, self.kitty.program), ([], ["x"]))


class PressTest(LauncherTestCase):
    def test_the_press_pushes_one_mode_holding_every_chord_key_and_ending_key_each_handing_itself_back(self) -> None:
        self.kitty.press()

        (mode,) = self.kitty.stack
        expected = {parse_shortcut(name): name for name in ("z", "shift+h", "bar", "g", "o", *ENDING_KEYS)}
        self.assertEqual(set(mode.keymap), set(expected))
        for key, name in expected.items():
            (definition,) = mode.keymap[key]
            assert isinstance(definition, FakeKeyDefinition)
            self.assertEqual((definition.trigger, definition.definition), (key, KEY_ACTION.format(name)))
        self.assertEqual(self.kitty.boss.ran, [])


def _failing_at(failing_key: str, chords: Chords) -> Chords:
    """`chords`, their navigation reducer raising at the key named `failing_key`."""

    def step(path: Sequence[ChordNode], key: str) -> Move:
        if key == failing_key:
            raise RuntimeError("broken on purpose")
        return chords.step(path, key)

    return dataclasses.replace(chords, step=step)


class EndingTest(LauncherTestCase):
    def test_esc_backspace_at_the_root_and_each_leader_key_end_the_chord_with_nothing_run(self) -> None:
        for key in ENDING_KEYS:
            with self.subTest(key=key):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.press()

                kitty.type(key, "z")

                self.assertEqual((kitty.boss.ran, kitty.stack, kitty.boss.errors), ([], [], []))
                self.assertEqual(kitty.program, ["z"])
                self.assertEqual(kitty.boss.mappings.bells, 0)

    def test_the_leader_key_toggles_the_chord(self) -> None:
        self.kitty.press()
        self.kitty.type(LEADER_KEY)
        self.kitty.press()

        self.kitty.type("z")

        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])
        self.assertEqual((self.kitty.stack, self.kitty.program), ([], []))

    def test_a_failing_navigation_reducer_ends_the_chord_and_its_error_goes_on(self) -> None:
        kitty = Kitty(MemoryChords(_failing_at("z", self.chords)))
        kitty.press()

        with self.assertRaisesRegex(RuntimeError, "broken on purpose"):
            kitty.type("z")

        self.assertEqual(kitty.stack, [])
        kitty.type("x")
        self.assertEqual((kitty.boss.ran, kitty.program), ([], ["x"]))

    def test_end_chord_ends_the_pending_chord_with_nothing_run(self) -> None:
        self.kitty.press()

        self.kitty.launcher.end_chord(self.kitty.boss)

        self.assertEqual(self.kitty.stack, [])
        self.kitty.type("z")
        self.assertEqual((self.kitty.boss.ran, self.kitty.program), ([], ["z"]))


class TypoTest(LauncherTestCase):
    def test_a_text_key_the_chord_spec_does_not_use_is_ignored_and_the_chord_stays_pending(self) -> None:
        self.assertTypoIgnoredAndChordStillPending("q")

    def test_a_shifted_key_the_chord_spec_does_not_use_is_ignored_and_the_chord_stays_pending(self) -> None:
        self.assertTypoIgnoredAndChordStillPending("shift+q")

    def test_a_chord_key_unbound_at_this_level_is_ignored_and_the_chord_stays_pending(self) -> None:
        self.assertTypoIgnoredAndChordStillPending("o")  # bound only under `g`

    def test_a_bare_modifier_press_leaves_the_chord_pending(self) -> None:
        self.kitty.press()
        (mode,) = self.kitty.stack

        self.kitty.type("left_shift", "left_control")

        self.assertEqual(self.kitty.stack, [mode])
        self.assertEqual(self.kitty.boss.ran, [])
        self.kitty.type("shift+h")
        self.assertEqual(self.kitty.boss.ran, [("move_window left", self.kitty.target)])
        self.assertEqual(self.kitty.stack, [])


class RootLeafTest(LauncherTestCase):
    def test_a_root_leaf_runs_once_against_the_target_window_once_the_mode_is_off(self) -> None:
        self.kitty.press()

        self.kitty.type("z")

        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])
        self.assertEqual(self.kitty.boss.stack_depths, [0])
        self.assertEqual(self.kitty.stack, [])
        self.assertEqual((self.kitty.boss.errors, self.kitty.boss.closing), ([], []))

    def test_shifted_and_named_keys_run_their_leaves(self) -> None:
        for key, action in (("shift+h", "move_window left"), ("bar", "launch --location=vsplit")):
            with self.subTest(key=key):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.press()

                kitty.type(key)

                self.assertEqual(kitty.boss.ran, [(action, kitty.target)])

    def test_keys_typed_straight_after_the_press_are_read_in_order_and_the_next_key_reaches_the_program(self) -> None:
        self.kitty.press()
        self.kitty.type("z", "x")
        self.kitty.press()
        self.kitty.type("shift+h")

        self.assertEqual(actions(self.kitty), ["close_window", "move_window left"])
        self.assertEqual(self.kitty.program, ["x"])
        self.assertEqual(self.kitty.stack, [])

    def test_a_leaf_kitty_runs_nothing_for_shows_in_the_error_window(self) -> None:
        self.kitty.boss.consumed = False
        self.kitty.press()

        self.kitty.type("z")

        self.assertEqual(
            self.kitty.boss.errors,
            [
                (
                    ERROR_TITLE,
                    "kitty ran nothing for `close_window`: no such action, or it does nothing in the Target window.",
                )
            ],
        )
        self.assertEqual(self.kitty.stack, [])

    def test_a_leaf_raising_leaves_the_mode_off_the_stack(self) -> None:
        self.kitty.boss.failure = RuntimeError("broken on purpose")
        self.kitty.press()

        with self.assertRaisesRegex(RuntimeError, "broken on purpose"):
            self.kitty.type("z")

        self.assertEqual(self.kitty.stack, [])

    def test_the_leaf_runs_against_the_window_the_press_came_from(self) -> None:
        launcher = Launcher()
        boss = self.kitty.boss
        launcher.press(boss, OTHER_ID, self.memory, mode_internals, self.kitty.popups_now, ERROR_TITLE)

        launcher.key(boss, OTHER_ID, MODE_NAME, "z", ERROR_TITLE)

        self.assertEqual(boss.ran, [("close_window", boss.window_id_map[OTHER_ID])])


class FreshLauncherCopyTest(LauncherTestCase):
    def test_a_key_reaching_a_launcher_with_no_chord_pending_only_ends_the_mode(self) -> None:
        self.kitty.press()
        self.kitty.launcher = Launcher()  # kitten_loading loaded a fresh copy: a source file changed

        self.kitty.type("z", "z")

        self.assertEqual((self.kitty.boss.ran, self.kitty.stack), ([], []))
        self.assertEqual(self.kitty.program, ["z"])


NESTED_SPEC: Final = [
    {"key": "z", "action": "close_window", "desc": "close"},
    {"key": "bar", "action": "launch --location=vsplit", "desc": "split"},
    {
        "key": "g",
        "group": "+go",
        "children": [
            {"key": "o", "action": "goto_tab 1", "desc": "tab 1"},
            {"key": "shift+o", "action": "goto_tab 2", "desc": "tab 2"},
            {"key": "slash", "action": "goto_tab 3", "desc": "tab 3"},
            {
                "key": "w",
                "group": "+window",
                "children": [
                    {"key": "z", "action": "close_tab", "desc": "close tab"},
                    {"key": "bar", "action": "launch --location=hsplit", "desc": "split"},
                ],
            },
        ],
    },
]
"""Two levels of prefixes: `o` bound only under `g`, a shifted and a named key below a prefix, and the root's `z` and
`bar` bound again, to other leaves, two levels down."""


class NestedChordTest(LauncherTestCase):
    spec = NESTED_SPEC

    def ran(self, *typed: str) -> list[str]:
        """The actions a fresh chord, pressed then typed `typed`, ran, each checked to run against the Target window
        with the mode off kitty's stack."""
        kitty = Kitty(MemoryChords(self.chords))
        kitty.press()
        kitty.type(*typed)
        self.assertEqual(kitty.stack, [])
        self.assertEqual(kitty.boss.stack_depths, [0] * len(kitty.boss.ran))
        self.assertTrue(all(window is kitty.target for _, window in kitty.boss.ran))
        return [action for action, _ in kitty.boss.ran]

    def test_a_leaf_two_prefixes_down_runs_once_against_the_target_window_with_the_mode_on_the_stack_until_then(
        self,
    ) -> None:
        self.kitty.press()
        (mode,) = self.kitty.stack

        for prefix in ("g", "w"):
            self.kitty.type(prefix)
            self.assertEqual(self.kitty.stack, [mode])
            self.assertEqual((self.kitty.boss.ran, self.kitty.program), ([], []))
        self.kitty.type("z", "x")

        self.assertEqual(self.kitty.boss.ran, [("close_tab", self.kitty.target)])
        self.assertEqual(self.kitty.boss.stack_depths, [0])
        self.assertEqual((self.kitty.stack, self.kitty.program), ([], ["x"]))
        self.assertEqual((self.kitty.boss.errors, self.kitty.boss.mappings.bells), ([], 0))

    def test_backspace_after_a_prefix_returns_to_the_level_above_where_its_leaves_run_and_the_prefixs_do_not(
        self,
    ) -> None:
        # `o`, bound only under `g`, is a typo at the root
        self.assertTypoIgnoredAndChordStillPending("g", "backspace", "o")

    def test_backspace_goes_up_one_level_per_press(self) -> None:
        cases: tuple[tuple[tuple[str, ...], list[str]], ...] = (
            (("g", "w", "backspace", "o"), ["goto_tab 1"]),
            (("g", "w", "backspace", "z"), []),  # a typo under `g`: the chord stays pending
            (("g", "w", "backspace", "backspace", "z"), ["close_window"]),
            (("g", "w", "backspace", "backspace", "o", "bar"), ["launch --location=vsplit"]),
        )
        for typed, ran in cases:
            with self.subTest(typed=typed):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.press()

                kitty.type(*typed)

                self.assertEqual([action for action, _ in kitty.boss.ran], ran)
                self.assertEqual(kitty.program, [])

    def test_backspace_at_the_root_after_going_up_ends_the_chord_with_nothing_run(self) -> None:
        self.kitty.press()

        self.kitty.type("g", "w", "backspace", "backspace", "backspace", "z")

        self.assertEqual((self.kitty.boss.ran, self.kitty.stack), ([], []))
        self.assertEqual(self.kitty.program, ["z"])

    def test_shifted_and_named_keys_below_a_prefix_run_their_leaves(self) -> None:
        cases = (
            (("g", "shift+o"), "goto_tab 2"),
            (("g", "slash"), "goto_tab 3"),
            (("g", "w", "bar"), "launch --location=hsplit"),
        )
        for typed, action in cases:
            with self.subTest(typed=typed):
                self.assertEqual(self.ran(*typed), [action])

    def test_a_key_name_used_at_two_levels_is_one_mode_key_running_the_leaf_of_the_chords_level(self) -> None:
        self.kitty.press()
        (mode,) = self.kitty.stack

        for name in ("z", "bar"):
            (definition,) = mode.keymap[parse_shortcut(name)]
            assert isinstance(definition, FakeKeyDefinition)
            self.assertEqual(definition.definition, KEY_ACTION.format(name))
        self.assertEqual(self.ran("z"), ["close_window"])
        self.assertEqual(self.ran("g", "w", "z"), ["close_tab"])
        self.assertEqual(self.ran("bar"), ["launch --location=vsplit"])
        self.assertEqual(self.ran("g", "w", "bar"), ["launch --location=hsplit"])

    def test_a_typo_below_a_prefix_leaves_the_chord_pending_at_that_level(self) -> None:
        self.kitty.press()
        (mode,) = self.kitty.stack

        self.kitty.type("g", "q", "z")  # `z` is bound at the root and two levels down, not under `g`

        self.assertEqual(self.kitty.stack, [mode])
        self.assertEqual((self.kitty.boss.ran, self.kitty.program), ([], []))
        self.kitty.type("o")
        self.assertEqual(self.kitty.boss.ran, [("goto_tab 1", self.kitty.target)])
        self.assertEqual(self.kitty.stack, [])

    def test_esc_and_each_leader_key_below_a_prefix_end_the_chord_with_nothing_run(self) -> None:
        for key in (name for name in ENDING_KEYS if name != "backspace"):
            with self.subTest(key=key):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.press()

                kitty.type("g", "w", key, "x")

                self.assertEqual((kitty.boss.ran, kitty.stack, kitty.boss.errors), ([], [], []))
                self.assertEqual(kitty.program, ["x"])

    def test_a_leaf_below_a_prefix_kitty_runs_nothing_for_shows_in_the_error_window_with_the_mode_off(self) -> None:
        self.kitty.boss.consumed = False
        self.kitty.press()

        self.kitty.type("g", "w", "z")

        self.assertEqual(
            self.kitty.boss.errors,
            [
                (
                    ERROR_TITLE,
                    "kitty ran nothing for `close_tab`: no such action, or it does nothing in the Target window.",
                )
            ],
        )
        self.assertEqual(self.kitty.stack, [])
        self.kitty.type("x")
        self.assertEqual(self.kitty.program, ["x"])

    def test_a_leaf_below_a_prefix_raising_leaves_the_mode_off_the_stack(self) -> None:
        self.kitty.boss.failure = RuntimeError("broken on purpose")
        self.kitty.press()

        with self.assertRaisesRegex(RuntimeError, "broken on purpose"):
            self.kitty.type("g", "w", "z")

        self.assertEqual(self.kitty.stack, [])


class KittyInternalsTest(LauncherTestCase):
    def assertNamedAndNothingPushed(self, error: KittyInternalsMissing, name: str, stack: list[object]) -> None:
        self.assertEqual(str(error), f"kitty has no `{name}`, {MISSING}")
        self.assertEqual(stack, [])

    def test_a_boss_without_a_mode_stack_is_named(self) -> None:
        with self.assertRaises(KittyInternalsMissing) as raised:
            Launcher().press(FakeBoss({}), TARGET_ID, self.memory, mode_internals, self.kitty.popups_now, ERROR_TITLE)  # pyright: ignore[reportArgumentType] -- the point: no mappings
        self.assertNamedAndNothingPushed(raised.exception, "Boss.mappings", [])

    def test_a_missing_or_changed_part_of_the_mode_stack_is_named_and_nothing_pushed(self) -> None:
        class WithoutPush(FakeMappings):
            _push_keyboard_mode = None  # pyright: ignore[reportAssignmentType, reportIncompatibleMethodOverride] -- the point: gone

        def push_taking_a_name(name: str) -> None:
            raise AssertionError(name)

        class WithoutPopIfIs(FakeMappings):
            pop_keyboard_mode_if_is = None  # pyright: ignore[reportAssignmentType, reportIncompatibleMethodOverride] -- the point: gone

        class WithoutDispatch(FakeMappings):
            dispatch_possible_special_key = None  # pyright: ignore[reportAssignmentType, reportIncompatibleMethodOverride] -- the point: gone

        class WithoutRingBell(FakeMappings):
            ring_bell = None  # pyright: ignore[reportAssignmentType, reportIncompatibleMethodOverride] -- the point: gone

        # kitty's push changed to take a mode's name: swapped on one fake, as no override may drop the parameter `mode`
        push_changed = FakeMappings()
        self.enterContext(mock.patch.object(push_changed, "_push_keyboard_mode", push_taking_a_name))
        cases = (
            ("WithoutPush", WithoutPush(), "Boss.mappings._push_keyboard_mode(mode)"),
            ("PushTakingAName", push_changed, "Boss.mappings._push_keyboard_mode(mode)"),
            ("WithoutPopIfIs", WithoutPopIfIs(), "Boss.mappings.pop_keyboard_mode_if_is(name)"),
            ("WithoutDispatch", WithoutDispatch(), "Boss.mappings.dispatch_possible_special_key(ev)"),
            ("WithoutRingBell", WithoutRingBell(), "Boss.mappings.ring_bell()"),
        )
        for label, mappings, name in cases:
            with self.subTest(name=name, mappings=label):
                kitty = Kitty(self.memory)
                kitty.boss.mappings = mappings
                with self.assertRaises(KittyInternalsMissing) as raised:
                    kitty.press()
                self.assertNamedAndNothingPushed(raised.exception, name, list(kitty.boss.mappings.keyboard_mode_stack))

    def test_a_boss_that_cannot_run_actions_is_named_and_nothing_pushed(self) -> None:
        mappings = FakeMappings()
        boss = FakeBoss({})
        boss.mappings = mappings  # pyright: ignore[reportAttributeAccessIssue] -- a Boss with a mode stack and no combine

        with self.assertRaises(KittyInternalsMissing) as raised:
            Launcher().press(boss, TARGET_ID, self.memory, mode_internals, self.kitty.popups_now, ERROR_TITLE)  # pyright: ignore[reportArgumentType] -- the point: no combine

        self.assertNamedAndNothingPushed(raised.exception, "Boss.combine", list(mappings.keyboard_mode_stack))


class ChordKeysTest(LauncherTestCase):
    def assertLeftOut(self, keys: Sequence[str], reason: str, kept: Sequence[str]) -> None:
        """Building the mode from chord keys `keys` leaves one out for `reason`, and holds `kept` and the ending keys,
        each handing itself back."""
        built: BuiltMode = build_mode(self.chords, keys, MODE_INTERNALS, {})
        self.assertEqual(built.unreadable, (reason,))
        held: dict[SingleKey, str] = {}
        for key, (definition,) in built.mode.keymap.items():
            assert isinstance(definition, FakeKeyDefinition)
            held[key] = definition.definition
        self.assertEqual(held, {parse_shortcut(name): KEY_ACTION.format(name) for name in (*kept, *ENDING_KEYS)})

    def test_a_chord_key_kitty_reads_as_a_key_that_ends_the_chord_is_named_and_left_out_and_the_ending_key_kept(
        self,
    ) -> None:
        for chord_key, ending in (("escape", "escape"), ("esc", "escape"), ("ctrl+space", "ctrl+space")):
            with self.subTest(chord_key=chord_key):
                reason = f"kitty reads the chord key `{chord_key}` as `{ending}`, which ends the chord"
                self.assertLeftOut(("z", chord_key), reason, ("z",))

    def test_a_key_kitty_reads_as_no_key_is_named_and_left_out(self) -> None:
        self.assertLeftOut(("z", "nonsense"), "kitty reads no key named `nonsense`", ("z",))

    def test_a_modifier_kitty_does_not_know_is_named_and_left_out(self) -> None:
        self.assertLeftOut(("hyperish+z", "z"), "kitty reads no key named `hyperish+z`: Invalid shortcut", ("z",))

    def test_a_key_of_the_keyboard_layout_only_is_named_and_left_out(self) -> None:
        reason = "kitty reads `XF86Back` only as a key of this keyboard layout, not as a key name"
        self.assertLeftOut(("XF86Back", "z"), reason, ("z",))

    def test_of_two_names_kitty_reads_as_one_key_the_later_is_named_and_left_out(self) -> None:
        self.assertLeftOut(("bar", "|"), "kitty reads the chord keys `bar` and `|` as the same key", ("bar",))


class PrebuiltModeTest(LauncherTestCase):
    def test_two_presses_with_no_edit_between_them_build_the_mode_once(self) -> None:
        self.kitty.press()
        (first,) = self.kitty.stack
        self.kitty.type("z")
        self.kitty.press()
        (second,) = self.kitty.stack
        self.kitty.type("shift+h")

        self.assertEqual(len(self.source.loaded), 1)
        self.assertIs(second, first)
        self.assertEqual(actions(self.kitty), ["close_window", "move_window left"])

    def test_the_kept_mode_holds_the_keys_that_end_a_chord(self) -> None:
        for key in ENDING_KEYS:
            with self.subTest(key=key):
                source = CountingSource(MemoryChords(self.chords))
                kitty = Kitty(source)
                kitty.press()
                kitty.type("z")
                kitty.press()

                kitty.type(key, "x")

                self.assertEqual(len(source.loaded), 1)
                self.assertEqual(actions(kitty), ["close_window"])
                self.assertEqual((kitty.stack, kitty.program), ([], ["x"]))

    def test_an_edit_between_presses_builds_the_mode_again(self) -> None:
        self.kitty.press()
        (first,) = self.kitty.stack
        self.kitty.type("z")
        self.memory.edits += 1
        self.kitty.press()
        (second,) = self.kitty.stack
        self.kitty.type("z")

        self.assertEqual(len(self.source.loaded), 2)
        self.assertIsNot(second, first)
        self.assertEqual(actions(self.kitty), ["close_window", "close_window"])

    def test_a_load_that_fails_pushes_nothing_and_the_next_press_loads_again(self) -> None:
        self.memory.failure = SyntaxError("the Chord spec is broken")

        with self.assertRaises(SyntaxError):
            self.kitty.press()
        self.assertEqual(self.kitty.stack, [])
        self.memory.failure = None
        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(len(self.source.loaded), 1)
        self.assertEqual(actions(self.kitty), ["close_window"])


class LauncherSourceChangeTest(LauncherTestCase):
    def test_a_copy_loaded_afresh_mid_chord_ends_the_mode_runs_nothing_and_its_first_press_builds_the_mode(
        self,
    ) -> None:
        self.kitty.press()
        self.kitty.launcher = Launcher()  # kitten_loading loaded a fresh copy: a source file changed

        self.kitty.type("z")
        self.assertEqual((self.kitty.boss.ran, self.kitty.stack), ([], []))
        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(len(self.source.loaded), 2)
        self.assertEqual(actions(self.kitty), ["close_window"])


class WarmUpTest(LauncherTestCase):
    """The launcher's warm-up as kitty starts (Launcher.warm_up), then the presses after it."""

    TYPO_NAMED: ClassVar[tuple[str, str]] = (ERROR_TITLE, f"{LEFT_OUT}\nkitty reads no key named `nonsense`")
    """kitty's error window for typo_spec_file's chord key, which the mode cannot hold."""

    def typo_spec_file(self) -> ChordSpecFile:
        """SPEC with one more chord, on a key kitty reads no name for."""
        return chord_spec_file(scratch_dir(self), [*SPEC, {"key": "nonsense", "action": "goto_tab 3"}])

    def test_a_warm_up_pushes_nothing_and_the_first_press_pushes_the_mode_it_built(self) -> None:
        self.kitty.warm_up()

        self.assertEqual(len(self.source.loaded), 1)
        self.assertEqual((self.kitty.stack, self.kitty.timers.started), ([], []))
        self.assertEqual(hooks(self.kitty.target), ([], []))
        self.kitty.press()
        self.kitty.type("z")
        self.assertEqual(len(self.source.loaded), 1)
        self.assertEqual(actions(self.kitty), ["close_window"])
        self.assertEqual((self.kitty.stack, self.kitty.boss.errors), ([], []))

    def test_a_warm_up_that_fails_keeps_nothing_and_the_first_press_builds_the_mode(self) -> None:
        self.memory.failure = SyntaxError("the Chord spec is broken")

        with self.assertRaises(SyntaxError):
            self.kitty.warm_up()
        self.assertEqual(self.kitty.stack, [])
        self.memory.failure = None
        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(len(self.source.loaded), 1)
        self.assertEqual(actions(self.kitty), ["close_window"])

    def test_a_chord_spec_edit_or_a_config_reload_after_the_warm_up_builds_the_mode_again_on_the_next_press(
        self,
    ) -> None:
        for change in ("a Chord spec edit", "a config reload"):
            with self.subTest(change=change):
                memory = MemoryChords(self.chords)
                source = CountingSource(memory)
                kitty = Kitty(source)
                kitty.warm_up()
                if change == "a config reload":
                    kitty.boss.mappings.reload_config()
                else:
                    memory.edits += 1

                kitty.press()
                kitty.type("z")

                self.assertEqual(len(source.loaded), 2)
                self.assertEqual(actions(kitty), ["close_window"])

    def test_a_warm_up_with_a_chord_pending_leaves_it_pending_on_the_mode_it_pushed(self) -> None:
        self.kitty.press()
        (mode,) = self.kitty.stack

        self.kitty.warm_up()

        self.assertEqual(self.kitty.stack, [mode])
        self.kitty.type("z")
        self.assertEqual(len(self.source.loaded), 1)
        self.assertEqual(actions(self.kitty), ["close_window"])

    def test_a_chord_key_the_mode_cannot_hold_is_named_once_at_the_first_press_and_not_at_the_warm_up(self) -> None:
        kitty = Kitty(self.typo_spec_file())

        kitty.warm_up()
        self.assertEqual(kitty.boss.errors, [])
        for _ in range(2):
            kitty.press()
            kitty.type("z")

        self.assertEqual(kitty.boss.errors, [self.TYPO_NAMED])
        self.assertEqual(actions(kitty), ["close_window", "close_window"])

    def test_a_chord_spec_edit_after_the_warm_up_that_keeps_a_chord_key_the_mode_cannot_hold_names_it_once(
        self,
    ) -> None:
        file = self.typo_spec_file()
        kitty = Kitty(file)
        kitty.warm_up()
        edit_chord_spec(file.spec, "SPEC.append({'key': 'u', 'action': 'goto_tab 2', 'desc': 'tab 2'})")

        kitty.press()
        kitty.type("u")

        self.assertEqual(kitty.boss.errors, [self.TYPO_NAMED])
        self.assertEqual(actions(kitty), ["goto_tab 2"])


class ChordSpecEditTest(unittest.TestCase):
    """Edits to a copy of the Chord spec file, between presses of one launcher."""

    def setUp(self) -> None:
        self.file = chord_spec_file(scratch_dir(self), SPEC)
        self.source = CountingSource(self.file)
        self.kitty = Kitty(self.source)
        self.kitty.press()
        self.kitty.type("z")

    def edit(self, line: str) -> None:
        edit_chord_spec(self.file.spec, line)

    def test_a_chord_added_runs_on_the_next_press(self) -> None:
        self.edit("SPEC.append({'key': 'u', 'action': 'goto_tab 2', 'desc': 'tab 2'})")

        self.kitty.press()
        self.kitty.type("u")

        self.assertEqual(actions(self.kitty), ["close_window", "goto_tab 2"])

    def test_a_chord_moved_runs_at_its_new_key_on_the_next_press_and_its_old_key_runs_nothing(self) -> None:
        self.edit("SPEC[0]['key'] = 'y'")

        self.kitty.press()
        self.kitty.type("y")
        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(actions(self.kitty), ["close_window", "close_window"])

    def test_a_chord_relabelled_is_built_again_with_its_new_label_on_the_next_press(self) -> None:
        self.edit("SPEC[0]['desc'] = 'close it'")

        self.kitty.press()

        self.assertEqual(len(self.source.loaded), 2)
        self.assertEqual(_DESC(self.source.loaded[-1].trie.children["z"]), "close it")

    def test_an_edit_to_the_chord_trie_or_the_navigation_reducer_beside_it_builds_the_mode_again(self) -> None:
        for builds, name in enumerate(("chord_trie.py", "which_key_nav.py"), start=2):
            with self.subTest(name=name):
                edit_chord_spec(self.file.spec.with_name(name), "# edited")

                self.kitty.press()
                self.kitty.type("z")

                self.assertEqual(len(self.source.loaded), builds)

    def test_an_edit_while_a_chord_is_pending_leaves_it_on_the_build_it_started_with(self) -> None:
        self.kitty.press()
        self.edit("SPEC[0]['action'] = 'goto_tab 9'")

        self.kitty.type("z")
        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(actions(self.kitty), ["close_window", "close_window", "goto_tab 9"])


class KeptModeTest(unittest.TestCase):
    """The kitten hands the launcher a new ChordSpecFile, with a new key action, on every press."""

    def setUp(self) -> None:
        self.spec = chord_spec_file(scratch_dir(self), SPEC).spec
        self.source = CountingSource(self.chord_spec_file(KEY_ACTION))
        self.kitty = Kitty(self.source)
        self.kitty.press()
        self.kitty.type("z")

    def chord_spec_file(self, key_action: str, mode_name: str = MODE_NAME) -> ChordSpecFile:
        """The Chord spec file as the kitten hands it on a press: its key action a new object each time."""
        return ChordSpecFile(
            self.spec,
            mode_name,
            partial(str.format, key_action),
            partial(str.format, SHORTCUT_ACTION),
            LEADER_KEY,
            unknown_counts,
        )

    def test_the_next_press_with_the_same_key_action_pushes_the_kept_mode(self) -> None:
        self.source.inner = self.chord_spec_file(KEY_ACTION)

        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(len(self.source.loaded), 1)
        self.assertEqual(actions(self.kitty), ["close_window", "close_window"])

    def test_a_kitten_moved_by_a_kitty_conf_reload_builds_the_mode_again_with_its_new_key_action(self) -> None:
        moved = "kitten moved/leader_chord_kitten.py key {}"
        self.source.inner = self.chord_spec_file(moved)

        self.kitty.press()

        (mode,) = self.kitty.stack
        (definition,) = mode.keymap[parse_shortcut("z")]
        assert isinstance(definition, FakeKeyDefinition)
        self.assertEqual(len(self.source.loaded), 2)
        self.assertEqual(definition.definition, moved.format("z"))

    def test_a_mode_name_changed_builds_the_mode_again_under_its_new_name(self) -> None:
        self.source.inner = self.chord_spec_file(KEY_ACTION, "leader_chord_renamed")

        self.kitty.press()

        (mode,) = self.kitty.stack
        self.assertEqual(len(self.source.loaded), 2)
        self.assertEqual(mode.name, "leader_chord_renamed")


class MalformedEntryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.file = chord_spec_file(scratch_dir(self), MALFORMED_SPEC)

    def press(self) -> Kitty:
        kitty = Kitty(self.file)
        kitty.press()
        return kitty

    def test_the_other_chords_run_and_nothing_shows_in_the_error_window(self) -> None:
        for key, action in (("c", "close_window"), ("bar", "launch --location=vsplit")):
            with self.subTest(key=key):
                kitty = self.press()

                kitty.type(key)

                self.assertEqual(actions(kitty), [action])
                self.assertEqual(kitty.boss.errors, [])

    def test_a_malformed_entry_is_left_out_of_the_mode_and_its_key_runs_nothing(self) -> None:
        (mode,) = self.press().stack
        self.assertEqual(set(mode.keymap), {parse_shortcut(name) for name in ("c", "bar", "w", "h", *ENDING_KEYS)})
        for key in ("x", "e"):
            with self.subTest(key=key):
                kitty = self.press()

                kitty.type(key)

                self.assertEqual(kitty.boss.ran, [])

    def test_the_skips_are_recorded_as_the_chord_trie_records_them(self) -> None:
        source = CountingSource(self.file)
        kitty = Kitty(source)

        kitty.press()

        (chords,) = source.loaded
        self.assertEqual(_WARNINGS(chords.trie), _WARNINGS(_BUILD_TRIE(MALFORMED_SPEC)))
        self.assertEqual(kitty.boss.errors, [])


class UnreadableChordKeyTest(unittest.TestCase):
    """A Chord spec with a key kitty cannot read and a key kitty reads as Esc, which ends a chord."""

    def setUp(self) -> None:
        typos = [{"key": "nonsense", "action": "goto_tab 3"}, {"key": "esc", "action": "goto_tab 4"}]
        self.file = chord_spec_file(scratch_dir(self), [*SPEC, *typos])
        self.kitty = Kitty(self.file)

    def test_the_chord_keys_the_mode_cannot_hold_are_named_in_the_error_window_and_every_other_chord_runs(self) -> None:
        self.kitty.press()
        self.kitty.type("z")

        reasons = (
            "kitty reads no key named `nonsense`",
            "kitty reads the chord key `esc` as `escape`, which ends the chord",
        )
        self.assertEqual(self.kitty.boss.errors, [(ERROR_TITLE, "\n".join((LEFT_OUT, *reasons)))])
        self.assertEqual(actions(self.kitty), ["close_window"])

    def test_esc_still_ends_the_chord_with_nothing_run(self) -> None:
        self.kitty.press()

        self.kitty.type("escape", "x")

        self.assertEqual((self.kitty.boss.ran, self.kitty.stack, self.kitty.program), ([], [], ["x"]))

    def test_it_is_named_once_per_build_so_again_after_an_edit_or_a_config_reload(self) -> None:
        for _ in range(2):
            self.kitty.press()
            self.kitty.type("z")
        self.assertEqual(len(self.kitty.boss.errors), 1)
        edit_chord_spec(self.file.spec, "# edited, the typo kept")

        self.kitty.press()

        self.assertEqual(len(self.kitty.boss.errors), 2)
        self.kitty.boss.mappings.reload_config()
        self.kitty.press()
        self.assertEqual(len(self.kitty.boss.errors), 3)


class NoFileWrittenTest(unittest.TestCase):
    def test_presses_around_a_chord_spec_edit_write_no_file(self) -> None:
        home, scratch = scratch_dir(self), scratch_dir(self)
        file = chord_spec_file(scratch, SPEC)
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(home), "XDG_CACHE_HOME": str(home / "cache")}))
        self.enterContext(mock.patch.object(sys, "dont_write_bytecode", True))  # as kitty runs
        before = files(home, scratch)
        kitty = Kitty(file)

        kitty.press()
        kitty.type("z")
        edit_chord_spec(file.spec, "SPEC.append({'key': 'u', 'action': 'goto_tab 2'})")
        kitty.press()
        kitty.type("u")

        self.assertEqual(actions(kitty), ["close_window", "goto_tab 2"])
        self.assertEqual(files(home, scratch), before)


def files(*roots: Path) -> set[Path]:
    """Every file and directory under `roots`."""
    return {path for root in roots for path in root.rglob("*")}


class KittyShortcutTest(LauncherTestCase):
    """kitty's root shortcuts, mapped in the fake kitty's kitty.conf: some on keys of their own, one on a root leaf
    key (`z`), one on a prefix key (`g`), one on a key bound only below the prefix (`o`), and one on a Leader key."""

    PICKER: ClassVar[str] = "kitten picker_kitten.py windows"

    def setUp(self) -> None:
        super().setUp()
        mappings = self.kitty.boss.mappings
        mappings.map("ctrl+t", "new_tab", "new_tab_with_cwd")  # kitty's own, then kitty.conf's override
        mappings.map("ctrl+shift+i", self.PICKER)
        mappings.map("z", "new_window")
        mappings.map("g", "next_layout")
        mappings.map("o", "new_os_window")
        mappings.map(LEADER_KEY, "kitten leader_chord_kitten.py")
        self.opened: list[object] = []
        """The windows the Picker opened over, in order."""
        self.kitty.boss.kittens[self.PICKER] = self.opened.append

    def test_a_kitty_shortcut_mid_chord_ends_the_chord_then_runs_as_kitty_runs_it_at_the_root(self) -> None:
        for path in ((), ("g",)):
            with self.subTest(path=path):
                kitty = Kitty(self.memory)
                kitty.boss.mappings.keyboard_modes = self.kitty.boss.mappings.keyboard_modes
                kitty.press()

                kitty.type(*path, "ctrl+t", "z")  # z, a root leaf, reaches the program: the chord ended

                # The last definition, as kitty picks it, against the Target window, as kitty runs a root shortcut
                # pressed there; once the mode is off kitty's stack.
                self.assertEqual(kitty.boss.ran, [("new_tab_with_cwd", kitty.target)])
                self.assertEqual(kitty.boss.stack_depths, [0])
                self.assertEqual((kitty.stack, kitty.program), ([], ["z"]))

    def test_a_pickers_key_mid_chord_ends_the_chord_and_opens_the_picker_over_the_target_window(self) -> None:
        self.kitty.press()

        self.kitty.type("ctrl+shift+i")

        self.assertEqual(self.opened, [self.kitty.target])
        self.assertEqual(self.kitty.boss.stack_depths, [0])
        self.assertEqual(self.kitty.stack, [])

    def test_a_chord_key_at_this_level_that_is_also_a_kitty_shortcut_acts_as_the_chord_key(self) -> None:
        self.kitty.press()
        self.kitty.type("z")
        self.kitty.press()
        self.kitty.type("g", "o")

        target = self.kitty.target
        self.assertEqual(self.kitty.boss.ran, [("close_window", target), ("goto_tab 1", target)])
        self.assertEqual(self.kitty.stack, [])

    def test_a_leader_key_that_is_also_a_kitty_shortcut_still_ends_the_chord_and_never_starts_one(self) -> None:
        self.kitty.press()

        self.kitty.type(LEADER_KEY, "z")

        self.assertEqual((self.kitty.boss.ran, self.kitty.stack, self.kitty.program), ([], [], ["z"]))

    def test_a_chord_key_of_another_level_that_is_also_a_kitty_shortcut_is_a_typo_at_this_level(self) -> None:
        self.assertTypoIgnoredAndChordStillPending("o")

    def test_a_shortcut_reaching_a_launcher_with_no_chord_pending_takes_the_mode_off_and_runs(self) -> None:
        self.kitty.press()
        self.kitty.launcher = Launcher()  # kitten_loading loaded a fresh copy: a source file changed

        self.kitty.type("ctrl+t")

        self.assertEqual(self.kitty.boss.ran, [("new_tab_with_cwd", None)])
        self.assertEqual(self.kitty.boss.stack_depths, [0])
        self.assertEqual(self.kitty.stack, [])

    def test_each_copy_keeps_its_root_shortcuts_keys_and_map_options_and_hands_back_its_action(self) -> None:
        trigger, rest = parse_shortcut("ctrl+p"), (parse_shortcut("f"),)
        options = FakeKeyMapOptions(allow_fallback=())
        self.kitty.boss.mappings.root[trigger] = [FakeKeyDefinition(True, trigger, rest, "kitten hints", options)]

        self.kitty.press()

        (mode,) = self.kitty.stack
        self.assertEqual(
            mode.keymap[trigger],
            [FakeKeyDefinition(True, trigger, rest, SHORTCUT_ACTION.format("kitten hints"), options)],
        )
        new_tab = parse_shortcut("ctrl+t")
        self.assertEqual(
            mode.keymap[new_tab],
            [
                FakeKeyDefinition(trigger=new_tab, definition=SHORTCUT_ACTION.format(d))
                for d in ("new_tab", "new_tab_with_cwd")
            ],
        )


class RootShortcutCopyTest(LauncherTestCase):
    def test_two_presses_copy_kittys_root_shortcuts_once(self) -> None:
        self.kitty.boss.mappings.map("ctrl+t", "new_tab", "new_tab_with_cwd")
        self.kitty.boss.mappings.map("ctrl+shift+i", "kitten picker_kitten.py windows")
        copied: list[str] = []

        def copy(shortcut: RootShortcut, action: str) -> object:
            copied.append(action)
            return MODE_INTERNALS.shortcut_definition(shortcut, action)

        internals = dataclasses.replace(MODE_INTERNALS, shortcut_definition=copy)
        kitty = self.kitty
        kitty.launcher.press(kitty.boss, TARGET_ID, kitty.source, lambda: internals, kitty.popups_now, ERROR_TITLE)
        (first,) = kitty.stack
        kitty.type("ctrl+t")
        kitty.launcher.press(kitty.boss, TARGET_ID, kitty.source, lambda: internals, kitty.popups_now, ERROR_TITLE)
        (second,) = kitty.stack
        kitty.type("escape")

        self.assertEqual(len(copied), 3, "each of the three root definitions copied once, at the one build")
        self.assertEqual(len(self.source.loaded), 1)
        self.assertIs(second, first)
        self.assertEqual(actions(kitty), ["new_tab_with_cwd"])


WORKSPACE_PICKER: Final = "kitten picker_kitten.py workspaces"


class PickerGivesWayTest(LauncherTestCase):
    """The launcher's key pressed in the Command palette: the palette closes, handing the Target window back, and the
    chord takes that window, in the press's own call, so the keys typed while kitty removes the palette go to the mode,
    and once the chord ends to the Target window's program; a leaf that would open the palette again only closes it."""

    spec: ClassVar[Sequence[Mapping[str, object]]] = [
        *SPEC,
        {"key": "p", "action": PALETTE, "desc": "palette"},
        {"key": "w", "action": WORKSPACE_PICKER, "desc": "workspaces"},
    ]
    TIMINGS: Final = ((False, "before kitty removed it"), (True, "after kitty removed it"))
    """Whether kitty removes the palette before the leaf's key is typed, and that timing's subtest label."""

    def setUp(self) -> None:
        super().setUp()
        self.palette = self.open_palette(self.kitty)

    @staticmethod
    def open_palette(kitty: Kitty, *, gives_way_to_leader_chord: bool = True) -> FakeWindow:
        kitty.boss.kittens[PALETTE] = picker_kitten(kitty, PALETTE_KIND)
        kitty.boss.kittens[WORKSPACE_PICKER] = picker_kitten(kitty, ("picker", "workspaces"))
        kitty.floats.open(PALETTE_KIND, gives_way_to_leader_chord=gives_way_to_leader_chord)
        return kitty.boss.window_id_map[OVERLAY_ID]

    def pressed_in_the_palette(self) -> tuple[Kitty, FakeWindow]:
        """A fresh kitty with the palette open and the launcher's key pressed in it; and the palette's window."""
        kitty = Kitty(MemoryChords(self.chords))
        palette = self.open_palette(kitty)
        kitty.press_in(OVERLAY_ID)
        return kitty, palette

    def leaf_typed_in_the_palette(self, key: str, *, removed_first: bool) -> Kitty:
        """A fresh kitty with the palette open, the launcher's key pressed in it and `key` typed, kitty removing the
        palette before `key` when `removed_first`, after it otherwise."""
        kitty, _palette = self.pressed_in_the_palette()
        if removed_first:
            kitty.close_marked()
        kitty.type(key)
        if not removed_first:
            kitty.close_marked()
        return kitty

    def test_the_press_in_the_palette_hands_the_target_window_back_and_pushes_the_mode_in_the_same_call(self) -> None:
        self.kitty.press_in(OVERLAY_ID)

        self.assertEqual(self.kitty.boss.reorders, [(TARGET_ID, False, False)], "moved with the palette released")
        self.assertEqual(self.kitty.active, TARGET_ID)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.floats.tab))
        self.assertEqual(self.kitty.boss.closing, [self.palette])
        self.assertEqual(len(self.kitty.stack), 1)
        self.assertIn(self.palette, self.kitty.floats.tab.group, "kitty has not removed it yet")

    def test_a_key_typed_once_a_leaf_or_esc_ended_the_chord_before_kitty_removed_the_palette_reaches_the_program(
        self,
    ) -> None:
        """Issue 34 of the which-key-rust PRD: that key went to the dying palette, and nobody got it."""
        for ending, leaf in (("z", "close_window"), ("escape", None)):
            with self.subTest(ending=ending):
                kitty, palette = self.pressed_in_the_palette()

                kitty.type(ending, "x")

                self.assertEqual((kitty.program, kitty.received[OVERLAY_ID]), (["x"], []))
                self.assertEqual(kitty.boss.ran, [] if leaf is None else [(leaf, kitty.target)])
                self.assertIs(kitty.boss.window_id_map.get(OVERLAY_ID), palette, "kitty has not removed it yet")
                self.assertEqual((kitty.stack, kitty.boss.errors), ([], []))

    def test_the_chords_hook_on_the_target_window_hears_nothing_of_the_palettes_demotion(self) -> None:
        heard: list[tuple[bool, tuple[list[object], list[object]]]] = []
        self.kitty.target.actions_on_focus_change.append(
            lambda _window, focused: heard.append((focused, hooks(self.kitty.target)))
        )
        before = hooks(self.kitty.target)

        self.kitty.press_in(OVERLAY_ID)

        self.assertEqual(heard, [(True, before)], "the Target window's focus gain came before the chord's hook")
        self.assertEqual(self.kitty.boss.reorders, [(TARGET_ID, False, False)])
        (mode,) = self.kitty.stack
        self.assertNotEqual(hooks(self.kitty.target), before, "the chord's hook is on the Target window")
        self.kitty.close_marked()  # kitty removes the palette: no longer the top of its group, it moves no focus
        self.assertEqual((self.kitty.stack, len(heard)), ([mode], 1))
        self.kitty.move_focus(OTHER_ID)  # the hook is live: a focus loss ends the chord
        self.kitty.type("z")
        self.assertEqual((self.kitty.stack, self.kitty.received[OTHER_ID], self.kitty.boss.ran), ([], ["z"], []))

    def test_keys_typed_before_kitty_removed_the_palette_go_to_the_mode_and_the_leaf_runs_against_its_target(
        self,
    ) -> None:
        self.kitty.press_in(OVERLAY_ID)

        self.kitty.type(";", "z")

        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])
        self.assertEqual((self.kitty.program, self.kitty.stack, self.kitty.boss.errors), ([], [], []))
        self.kitty.close_marked()
        self.kitty.type("x")
        self.assertEqual(self.kitty.program, ["x"])

    def test_kitty_removing_the_palette_leaves_the_chord_pending(self) -> None:
        self.kitty.press_in(OVERLAY_ID)
        (mode,) = self.kitty.stack

        self.kitty.close_marked()

        self.assertEqual(self.kitty.stack, [mode])
        self.kitty.type("z")
        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])

    def test_a_leaf_that_would_open_the_palette_again_only_closes_it(self) -> None:
        for removed_first, typed in self.TIMINGS:
            with self.subTest(typed=typed):
                kitty = self.leaf_typed_in_the_palette("p", removed_first=removed_first)

                self.assertEqual(kitty.boss.ran, [(PALETTE, kitty.target)])
                self.assertEqual(len(kitty.floats.launched), 1, "no second palette")
                self.assertNotIn(FLOAT_MARK, vars(kitty.floats.tab))
                self.assertNotIn(GAVE_WAY_MARK, vars(kitty.target))
                self.assertEqual(kitty.boss.errors, [])

    def test_a_leaf_opening_another_picker_opens_it_over_the_target_window(self) -> None:
        for removed_first, typed in self.TIMINGS:
            with self.subTest(typed=typed):
                kitty = self.leaf_typed_in_the_palette("w", removed_first=removed_first)

                self.assertEqual(len(kitty.floats.launched), 2)
                self.assertIn(f"--next-to=id:{TARGET_ID}", kitty.floats.launched[-1])
                self.assertEqual(kitty.floats.launched[-1][-2:], ["picker", "workspaces"])
                self.assertEqual(kitty.boss.errors, [])

    def test_a_chord_pressed_later_in_the_target_window_opens_the_palette(self) -> None:
        self.kitty.press_in(OVERLAY_ID)
        self.kitty.type("p")
        self.kitty.close_marked()

        self.kitty.press()
        self.kitty.type("p")

        self.assertEqual(len(self.kitty.floats.launched), 2)

    def test_a_second_press_starts_a_chord_over_the_target_window_whose_palette_chord_opens_the_palette(self) -> None:
        """The first press handed the Target window back, so the second, kitty having removed the palette or not,
        finds nothing that gives way: its chord's `p` opens the palette."""
        for removed_first, typed in self.TIMINGS:
            with self.subTest(typed=typed):
                kitty, _palette = self.pressed_in_the_palette()
                if removed_first:
                    kitty.close_marked()

                kitty.press()
                kitty.type("p")

                self.assertEqual(kitty.boss.ran, [(PALETTE, kitty.target)])
                self.assertEqual(len(kitty.floats.launched), 2, "the palette opens again")
                self.assertEqual((kitty.stack, kitty.boss.errors), ([], []))

    def test_a_failed_build_leaves_the_palette_open(self) -> None:
        self.memory.failure = RuntimeError("broken on purpose")

        with self.assertRaisesRegex(RuntimeError, "broken on purpose"):
            self.kitty.press_in(OVERLAY_ID)

        self.assertEqual((self.kitty.boss.closing, self.kitty.stack), ([], []))
        self.assertIn(FLOAT_MARK, vars(self.kitty.floats.tab))

    def test_a_float_whose_kind_does_not_give_way_stays_open_and_the_chord_targets_it(self) -> None:
        kitty = Kitty(MemoryChords(self.chords))
        overlay = self.open_palette(kitty, gives_way_to_leader_chord=False)

        kitty.press_in(OVERLAY_ID)
        kitty.type("z")

        self.assertEqual(kitty.boss.closing, [])
        self.assertEqual(kitty.boss.ran, [("close_window", overlay)])

    def test_a_kitty_shortcut_typed_after_the_press_in_the_palette_opens_its_picker_over_the_target_window(
        self,
    ) -> None:
        for removed_first, typed in self.TIMINGS:
            with self.subTest(typed=typed):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.boss.mappings.map("ctrl+shift+w", WORKSPACE_PICKER)
                self.open_palette(kitty)
                kitty.press_in(OVERLAY_ID)
                if removed_first:
                    kitty.close_marked()
                kitty.type("ctrl+shift+w")
                if not removed_first:
                    kitty.close_marked()

                self.assertEqual(kitty.boss.ran, [(WORKSPACE_PICKER, kitty.target)])
                self.assertIn(f"--next-to=id:{TARGET_ID}", kitty.floats.launched[-1])
                self.assertEqual(kitty.floats.launched[-1][-2:], ["picker", "workspaces"])
                self.assertEqual((kitty.stack, kitty.boss.errors), ([], []))


class KittyConfReloadTest(LauncherTestCase):
    """kitty.conf read again (a config reload) between presses or mid-chord: kitty's root shortcuts in a new mapping,
    with kitty's new-tab shortcut mapped before the first press."""

    def setUp(self) -> None:
        super().setUp()
        self.mappings = self.kitty.boss.mappings
        self.mappings.map("ctrl+t", "new_tab")

    def chord_ended(self) -> object:
        """The mode a press pushed, once Esc ended its chord."""
        self.kitty.press()
        (mode,) = self.kitty.stack
        self.kitty.type("escape")
        return mode

    def test_presses_with_no_reload_between_them_build_the_mode_once(self) -> None:
        first, second, third = (self.chord_ended() for _ in range(3))

        self.assertEqual(len(self.source.loaded), 1)
        self.assertIs(second, first)
        self.assertIs(third, first)

    def test_a_reload_between_presses_builds_the_mode_again_once_even_with_kitty_conf_unchanged(self) -> None:
        first = self.chord_ended()
        self.mappings.reload_config()
        second = self.chord_ended()
        third = self.chord_ended()

        self.assertEqual(len(self.source.loaded), 2)
        self.assertIsNot(second, first)
        self.assertIs(third, second)

    def test_a_shortcut_a_reload_added_ends_the_next_chord_and_runs_against_the_target_window(self) -> None:
        self.chord_ended()
        self.mappings.reload_config()
        self.mappings.map("ctrl+n", "new_os_window")
        self.kitty.press()

        self.kitty.type("ctrl+n", "z")  # z, a root leaf, reaches the program: the chord ended

        self.assertEqual(self.kitty.boss.ran, [("new_os_window", self.kitty.target)])
        self.assertEqual(self.kitty.boss.stack_depths, [0])
        self.assertEqual((self.kitty.stack, self.kitty.program), ([], ["z"]))
        self.assertEqual(len(self.source.loaded), 2)

    def test_a_shortcut_a_reload_removed_is_ignored_mid_chord_as_any_unbound_key_and_the_chord_stays_pending(
        self,
    ) -> None:
        self.kitty.press()
        self.kitty.type("ctrl+t")  # its copy, made at the first build, runs
        self.assertEqual(self.kitty.boss.ran, [("new_tab", self.kitty.target)])
        self.mappings.reload_config()
        self.mappings.unmap("ctrl+t")

        self.assertTypoIgnoredAndChordStillPending("ctrl+t")

    def test_a_reload_while_a_chord_is_pending_leaves_it_on_the_build_it_started_with(self) -> None:
        self.kitty.press()
        self.mappings.reload_config()
        self.mappings.unmap("ctrl+t")
        self.mappings.map("ctrl+n", "new_os_window")

        self.kitty.type("ctrl+n")  # unknown to the mode the chord started with: ignored, the chord pending
        self.assertEqual((self.kitty.boss.ran, len(self.kitty.stack)), ([], 1))
        self.kitty.type("ctrl+t")  # its copy in that mode still ends the chord and runs
        self.kitty.press()
        self.kitty.type("ctrl+n")

        target = self.kitty.target
        self.assertEqual(self.kitty.boss.ran, [("new_tab", target), ("new_os_window", target)])
        self.assertEqual((self.kitty.stack, self.kitty.program), ([], []))
        self.assertEqual(len(self.source.loaded), 2)


def app_takes_focus_and_gives_it_back(kitty: Kitty) -> None:
    kitty.os_window_focus(False)
    kitty.os_window_focus(True)


class FocusLossTest(LauncherTestCase):
    """The Target window losing focus or closing ends the chord at once, inside kitty's callback for it."""

    def test_each_way_the_target_window_loses_focus_or_closes_ends_the_chord_before_any_key(self) -> None:
        # Each with the window the next key reaches, None when kitty has none left.
        cases: tuple[tuple[str, Callable[[Kitty], None], int | None], ...] = (
            ("a click on another pane, or a tab switch", lambda kitty: kitty.move_focus(OTHER_ID), OTHER_ID),
            ("another app taking focus, then giving it back", app_takes_focus_and_gives_it_back, TARGET_ID),
            ("its program exiting", lambda kitty: kitty.close_window(TARGET_ID), OTHER_ID),
            ("its OS window closing", Kitty.close_os_window, None),
        )
        for change, act, reached in cases:
            with self.subTest(change=change):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.press()

                act(kitty)

                self.assertEqual((kitty.stack, kitty.boss.ran, kitty.boss.errors), ([], [], []))
                self.assertEqual(hooks(kitty.target), ([], []))
                if reached is not None:
                    kitty.type("z")  # a chord key: a chord still pending would run its leaf
                    self.assertEqual((kitty.received[reached], kitty.boss.ran), (["z"], []))

    def test_the_target_window_gaining_focus_leaves_the_chord_pending(self) -> None:
        self.kitty.target.is_focused = False  # so the focus gain below is a change kitty reports
        self.kitty.press()
        (mode,) = self.kitty.stack

        self.kitty.target.focus_changed(True)

        self.assertEqual(self.kitty.stack, [mode])
        self.kitty.type("z")
        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])

    def test_a_focus_loss_mid_sequence_takes_kittys_sequence_mode_off_with_the_mode(self) -> None:
        self.kitty.press()
        self.kitty.stack.append(FakeMode(SEQUENCE_MODE))  # kitty's, for a multi-key root shortcut's first key

        self.kitty.move_focus(OTHER_ID)

        self.assertEqual(self.kitty.stack, [])
        self.kitty.type("z")
        self.assertEqual((self.kitty.received[OTHER_ID], self.kitty.boss.ran), (["z"], []))

    def test_a_mode_something_else_pushed_over_the_chords_stays_and_the_chords_goes_at_its_next_key(self) -> None:
        self.kitty.press()
        (mode,) = self.kitty.stack
        other = FakeMode("pushed_by_remote_control")
        self.kitty.stack.append(other)

        self.kitty.move_focus(OTHER_ID)

        self.assertEqual(self.kitty.stack, [mode, other])
        self.kitty.boss.mappings.pop_keyboard_mode_if_is(other.name)
        self.kitty.type("escape", "z")
        self.assertEqual((self.kitty.stack, self.kitty.received[OTHER_ID], self.kitty.boss.ran), ([], ["z"], []))

    def test_a_focus_change_once_the_chord_ended_ends_nothing(self) -> None:
        self.kitty.press()
        self.kitty.type("z")
        self.kitty.move_focus(OTHER_ID)
        self.kitty.press_in(OTHER_ID)
        (mode,) = self.kitty.stack

        self.kitty.close_window(TARGET_ID)

        self.assertEqual(self.kitty.stack, [mode])
        self.kitty.type("z")
        self.assertEqual(self.kitty.boss.ran[-1], ("close_window", self.kitty.window(OTHER_ID)))

    @staticmethod
    def move_focus_away(kitty: Kitty, hooked: list[tuple[list[object], list[object]]], _window: KittyWindow) -> None:
        """A kitten moving focus off the Target window, keeping what was hung on it as it did."""
        hooked.append(hooks(kitty.target))
        kitty.move_focus(OTHER_ID)

    def test_a_leaf_or_kitty_shortcut_that_moves_focus_ends_the_chord_once(self) -> None:
        cases = (("a leaf", "close_window", "z"), ("a kitty shortcut", "next_tab", "ctrl+tab"))
        for ending, action, key in cases:
            with self.subTest(ending=ending):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.boss.mappings.map("ctrl+tab", "next_tab")
                hooked: list[tuple[list[object], list[object]]] = []
                kitty.boss.kittens[action] = partial(self.move_focus_away, kitty, hooked)
                kitty.press()

                kitty.type(key)

                self.assertEqual(kitty.boss.ran, [(action, kitty.target)])
                self.assertEqual(hooked, [([], [])], "the chord ended, its hook off, before focus moved")
                self.assertEqual((kitty.stack, kitty.boss.errors), ([], []))
                self.assertEqual(hooks(kitty.target), ([], []))

    def test_the_hook_taken_off_inside_kittys_callback_skips_no_other_entry(self) -> None:
        heard: list[str] = []
        self.kitty.press()
        self.kitty.target.actions_on_focus_change.append(lambda _window, focused: heard.append(f"focused {focused}"))
        self.kitty.target.watchers.on_close.append(lambda _boss, _window, _event: heard.append("closed"))

        self.kitty.move_focus(OTHER_ID)
        self.kitty.close_window(TARGET_ID)

        self.assertEqual(heard, ["focused False", "closed"])
        self.assertEqual(self.kitty.stack, [])

    def test_a_target_window_lacking_a_list_the_hook_needs_is_named_and_nothing_pushed_or_closed(self) -> None:
        def without_focus_actions(window: FakeWindow) -> None:
            del window.actions_on_focus_change

        def without_close_watchers(window: FakeWindow) -> None:
            window.watchers = object()  # pyright: ignore[reportAttributeAccessIssue] -- the point: kitty changed it

        cases = (
            (without_focus_actions, "Window.actions_on_focus_change"),
            (without_close_watchers, "Window.watchers.on_close"),
        )
        for change, name in cases:
            for pressed_in in (TARGET_ID, OVERLAY_ID):
                with self.subTest(name=name, pressed_in=pressed_in):
                    kitty = Kitty(MemoryChords(self.chords))
                    kitty.floats.open(PALETTE_KIND)
                    change(kitty.window(pressed_in))

                    with self.assertRaises(KittyInternalsMissing) as raised:
                        kitty.press_in(pressed_in)

                    self.assertEqual(str(raised.exception), f"kitty has no `{name}`, {MISSING}")
                    self.assertEqual((kitty.stack, kitty.boss.closing), ([], []))

    def test_a_mode_stack_kitty_no_longer_lists_is_named_and_nothing_pushed(self) -> None:
        mappings = self.kitty.boss.mappings
        del mappings.keyboard_mode_stack

        with self.assertRaises(KittyInternalsMissing) as raised:
            self.kitty.press()

        self.assertEqual(str(raised.exception), f"kitty has no `Boss.mappings.keyboard_mode_stack`, {MISSING}")
        self.assertEqual(hooks(self.kitty.target), ([], []))

    def test_a_press_over_no_window_pushes_nothing(self) -> None:
        for window_id in (0, 99):  # none had focus; it closed
            with self.subTest(window_id=window_id):
                self.kitty.press_in(window_id)

                self.assertEqual((self.kitty.stack, self.kitty.boss.ran, self.kitty.boss.errors), ([], [], []))


ROUNDS: Final = 20
"""How many times the many-chords tests end chords every way on one kitty."""
Words = tuple[str, ...]
"""The words of the trace lines a way of ending chords writes, in order."""


@dataclasses.dataclass(frozen=True, slots=True)
class BrokenAt:
    """`source`'s chords edited so that their navigation reducer raises at the key named `key`, under a stamp of its
    own: a press builds the mode again from them."""

    source: ChordSource
    key: str

    def stamp(self) -> Hashable:
        return (self.key, self.source.stamp())

    def load(self) -> Chords:
        return _failing_at(self.key, self.source.load())


def with_new_tab_shortcut(kitty: Kitty) -> Kitty:
    """`kitty`, its kitty.conf mapping ctrl+t to new_tab before any press builds the mode, which copies it: the
    shortcut kitty_shortcut types."""
    kitty.boss.mappings.map("ctrl+t", "new_tab")
    return kitty


def typed(*keys: str) -> Callable[[Kitty], None]:
    """A press, then the keys named `keys` typed."""

    def act(kitty: Kitty) -> None:
        kitty.press()
        kitty.type(*keys)

    return act


def raising(act: Callable[[Kitty], object]) -> Callable[[Kitty], None]:
    """`act`, which raises what the launcher raised to kitty, its error dropped: kitty's error window shows it."""

    def run(kitty: Kitty) -> None:
        try:
            _ = act(kitty)
        except (RuntimeError, KittyInternalsMissing):
            return
        raise AssertionError("the launcher raised nothing")

    return run


def kitty_shortcut(kitty: Kitty) -> None:
    """kitty's new-tab shortcut typed mid-chord (with_new_tab_shortcut)."""
    kitty.press()
    kitty.type("ctrl+t")


def another_pane_gaining_focus(kitty: Kitty) -> None:
    kitty.press()
    kitty.move_focus(OTHER_ID)
    kitty.move_focus(TARGET_ID)


def another_app_taking_focus(kitty: Kitty) -> None:
    kitty.press()
    app_takes_focus_and_gives_it_back(kitty)


def end_chord(kitty: Kitty) -> None:
    kitty.press()
    kitty.launcher.end_chord(kitty.boss)


def leaf_kitty_runs_nothing_for(kitty: Kitty) -> None:
    kitty.boss.consumed = False
    try:
        kitty.press()
        kitty.type("z")
    finally:
        kitty.boss.consumed = True


def leaf_raising(kitty: Kitty) -> None:
    kitty.boss.failure = RuntimeError("broken on purpose")
    try:
        kitty.press()
        kitty.type("z")
    finally:
        kitty.boss.failure = None


def reducer_raising(kitty: Kitty) -> None:
    """The navigation reducer raising at `bar` (BrokenAt), the kitty's own Chord spec back after."""
    source = kitty.source
    kitty.source = BrokenAt(source, "bar")
    try:
        kitty.press()
        kitty.type("bar")
    finally:
        kitty.source = source


def mode_taken_off_without_the_launcher_then_a_press(kitty: Kitty) -> None:
    """The kitten freeing the keyboard, its launcher failing to load; the next chord then ends with Esc."""
    kitty.press()
    kitty.boss.mappings.pop_keyboard_mode_if_is(MODE_NAME)
    kitty.press()
    kitty.type("escape")


def pressed_again_while_pending(kitty: Kitty) -> None:
    """The kitten's press reaching the launcher with the chord's mode still on kitty's stack (remote control, another
    map); the next chord then ends with Esc."""
    kitty.press()
    kitty.press()
    kitty.type("escape")


REPEATABLE_ENDINGS: Final[dict[str, tuple[Words, Callable[[Kitty], object]]]] = {
    "a root leaf": (("ran",), typed("z")),
    **{f"{key} at the root": (("cancelled",), typed(key)) for key in ENDING_KEYS},
    "a prefix, then Backspace and Esc": (("cancelled",), typed("g", "backspace", "escape")),
    "a leaf below a prefix": (("ran",), typed("g", "o")),
    "a typo, then a leaf": (("ran",), typed("q", "z")),
    "a kitty shortcut": (("cancelled",), kitty_shortcut),
    "another pane gaining focus": (("cancelled",), another_pane_gaining_focus),
    "another app taking focus": (("cancelled",), another_app_taking_focus),
    "end_chord": (("cancelled",), end_chord),
    "a leaf kitty runs nothing for": (("failed",), leaf_kitty_runs_nothing_for),
    "a leaf raising": (("failed",), raising(leaf_raising)),
    "the navigation reducer raising": (("failed",), raising(reducer_raising)),
    "a mode taken off without the launcher, then a press": (
        ("failed", "cancelled"),
        mode_taken_off_without_the_launcher_then_a_press,
    ),
    "a press while a chord is pending": (("cancelled", "cancelled"), pressed_again_while_pending),
}
"""The ways of pressing and ending chords that leave the fake kitty as they found it, so that a test can run them
again and again on one kitty (its new-tab shortcut mapped, with_new_tab_shortcut), each with the words of the trace
lines it writes."""


class TargetWindowHookTest(LauncherTestCase):
    """Whatever the press hangs on the Target window goes as the chord ends, however it ends."""

    def setUp(self) -> None:
        super().setUp()
        with_new_tab_shortcut(self.kitty)
        self.kitty.target.watchers.on_close.append(global_close_watcher)
        self.before = hooks(self.kitty.target)

    def assertNothingLeftOver(self, ending: str) -> None:
        self.assertEqual(hooks(self.kitty.target), self.before, ending)
        self.assertEqual(hooks(self.kitty.window(OTHER_ID)), ([], []), ending)

    def test_after_many_chords_ending_every_way_the_target_window_carries_nothing_left_over(self) -> None:
        kitty = self.kitty
        for _ in range(ROUNDS):
            for ending, (_words, end) in REPEATABLE_ENDINGS.items():
                _ = end(kitty)
                self.assertEqual(kitty.stack, [], ending)
                self.assertNothingLeftOver(ending)
        kitty.press()
        kitty.close_window(TARGET_ID)
        self.assertNothingLeftOver("the Target window closing")

    def test_a_copy_loaded_afresh_mid_chord_leaves_a_hook_that_takes_no_newer_copys_mode_off(self) -> None:
        kitty = self.kitty
        kitty.target.is_focused = False  # the move below is no loss kitty reports: the old hook stays to hear the close
        kitty.press()
        kitty.launcher = Launcher()  # kitten_loading loaded a fresh copy: a source file changed
        kitty.type("z")  # the fresh copy takes the old copy's mode off
        kitty.move_focus(OTHER_ID)
        kitty.press_in(OTHER_ID)
        (mode,) = kitty.stack

        kitty.close_window(TARGET_ID)  # the old copy's hook hears it

        self.assertEqual(kitty.stack, [mode])
        self.assertEqual(hooks(kitty.target), self.before, "the old copy's hook stayed on the closed window")
        kitty.type("z")
        self.assertEqual(kitty.boss.ran, [("close_window", kitty.window(OTHER_ID))])

    def test_a_copy_loaded_afresh_mid_chord_leaves_a_hook_that_goes_at_the_windows_next_focus_loss(self) -> None:
        kitty = self.kitty
        kitty.press()
        kitty.launcher = Launcher()  # kitten_loading loaded a fresh copy: a source file changed
        kitty.type("z")

        kitty.os_window_focus(False)

        self.assertEqual((kitty.stack, kitty.boss.ran, kitty.boss.errors), ([], [], []))
        self.assertNothingLeftOver("the old copy's hook, another app taking focus")


def mode_stack_gone_at_the_end(kitty: Kitty) -> None:
    kitty.press()
    del kitty.boss.mappings.keyboard_mode_stack
    kitty.launcher.end_chord(kitty.boss)


class TraceTest(LauncherTestCase):
    """The trace on: one line per chord in the trace log, on a clock 1 ms later at every read, starting at 1 ms."""

    spec: ClassVar[Sequence[Mapping[str, object]]] = PickerGivesWayTest.spec

    def setUp(self) -> None:
        super().setUp()
        self.scratch = scratch_dir(self)
        self.reads = itertools.count(MS_NS, MS_NS)
        self.log = self.scratch / TRACE_LOG
        with_new_tab_shortcut(self.kitty).traced = (self.clock, self.log)

    def clock(self) -> int:
        return next(self.reads)

    def traced_kitty(self, log: Path) -> Kitty:
        """A fresh kitty, its new-tab shortcut mapped (with_new_tab_shortcut), traced to `log` on this test's clock."""
        kitty = with_new_tab_shortcut(Kitty(MemoryChords(self.chords)))
        kitty.traced = (self.clock, log)
        return kitty

    def ending_words(self, act: Callable[[Kitty], object], label: str) -> list[str]:
        """The `end` of each trace line a fresh traced kitty writes as `act` presses and ends chords, in order."""
        log = self.scratch / f"{label}.trace"
        _ = act(self.traced_kitty(log))
        return [str(line["end"]) for line in lines_of(log)]

    def test_a_root_leaf_writes_one_line_with_the_press_the_key_and_ran_its_end_stamped_before_the_leaf_ran(
        self,
    ) -> None:
        self.kitty.boss.kittens["close_window"] = lambda _window: self.clock()  # the leaf's own work, later

        self.kitty.press()
        self.kitty.type("z")

        self.assertEqual(
            self.log.read_text(),
            '{"start_ns":1000000,"press":true,"keys":[{"key":"z","us":1000}],"end_us":2000,"end":"ran"}\n',
        )
        self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)

    def test_a_chord_on_the_press_after_a_config_reload_writes_one_line_as_the_mode_is_built_again(self) -> None:
        self.kitty.press()
        self.kitty.type("escape")
        self.kitty.boss.mappings.reload_config()

        self.kitty.press()  # kitty's root shortcuts in a new mapping: this press builds the mode again
        self.kitty.type("z")

        self.assertEqual(len(self.source.loaded), 2)
        lines = lines_of(self.log)
        self.assertEqual([(line["press"], line["end"]) for line in lines], [(True, "cancelled"), (True, "ran")])
        self.assertEqual(self.kitty.stack, [])

    def test_every_key_heard_is_stamped_in_order(self) -> None:
        self.kitty.press()
        self.kitty.type("g", "z", "backspace", "g", "o")  # a prefix, a typo there, Backspace up, the prefix, its leaf

        (line,) = lines_of(self.log)
        self.assertEqual(
            line["keys"],
            [
                {"key": key, "us": us}
                for key, us in (("g", 1000), ("z", 2000), ("backspace", 3000), ("g", 4000), ("o", 5000))
            ],
        )
        self.assertEqual((line["end_us"], line["end"]), (6000, "ran"))

    def test_each_way_a_chord_ends_writes_one_line_with_its_own_word(self) -> None:
        def then(change: Callable[[Kitty], object]) -> Callable[[Kitty], None]:
            def act(kitty: Kitty) -> None:
                kitty.press()
                _ = change(kitty)

            return act

        def in_the_palette(*keys: str) -> Callable[[Kitty], None]:
            def act(kitty: Kitty) -> None:
                PickerGivesWayTest.open_palette(kitty)
                kitty.press_in(OVERLAY_ID)
                kitty.type(*keys)

            return act

        def failing_load(kitty: Kitty) -> None:
            kitty.source = MemoryChords(self.chords, failure=RuntimeError("broken on purpose"))
            kitty.press()

        def mode_stack_missing_at_the_press(kitty: Kitty) -> None:
            del kitty.boss.mappings.keyboard_mode_stack
            kitty.press()

        def launcher_failing_to_load_mid_chord(kitty: Kitty) -> None:
            """kitten_loading dropped this copy to load its changed source, which failed: kitty's error window takes
            focus."""
            kitty.press()
            with mock.patch.dict(sys.modules):
                del sys.modules["leader_chord.launcher"]
                kitty.move_focus(OTHER_ID)

        cases: dict[str, tuple[Words, Callable[[Kitty], object]]] = {
            **REPEATABLE_ENDINGS,
            "a leaf typed in a Picker that gave way at the press": (("ran",), in_the_palette("z")),
            "a leaf that only closes the Picker that gave way": (("ran",), in_the_palette("p")),
            "Esc below a prefix": (("cancelled",), typed("g", "escape")),
            "the Target window closing": (("cancelled",), then(lambda kitty: kitty.close_window(TARGET_ID))),
            "its OS window closing": (("cancelled",), then(Kitty.close_os_window)),
            "the Chord spec failing to load at the press": (("failed",), raising(failing_load)),
            "a kitty internal missing at the press": (("failed",), raising(mode_stack_missing_at_the_press)),
            "a kitty internal missing at the end": (("failed",), raising(mode_stack_gone_at_the_end)),
            "a press over no window": (("failed",), lambda kitty: kitty.press_in(0)),
            "the launcher failing to load mid-chord": (("failed",), launcher_failing_to_load_mid_chord),
            "the wait's end with the popup's binary not installed": (
                ("failed",),
                then(lambda kitty: kitty.timers.expire()),
            ),
        }
        for index, (ending, (words, act)) in enumerate(cases.items()):
            with self.subTest(ending=ending):
                self.assertEqual(self.ending_words(act, str(index)), list(words))

    def test_a_launcher_copy_loaded_afresh_mid_chord_writes_one_failed_line_marked_with_no_press(self) -> None:
        cases = (("key", "z", "z"), ("shortcut", "ctrl+t", "new_tab"))
        for heard, typed, name in cases:
            with self.subTest(heard=heard):
                log = self.scratch / f"{heard}.trace"
                kitty = self.traced_kitty(log)
                self.reads = itertools.count(MS_NS, MS_NS)
                kitty.press()
                kitty.launcher = Launcher()  # kitten_loading loaded a fresh copy: a source file changed

                kitty.type(typed)
                kitty.move_focus(OTHER_ID)  # the old copy's hook hears it: that chord's line is written

                self.assertEqual(
                    log.read_text(),
                    f'{{"start_ns":2000000,"press":false,"keys":[{{"{heard}":"{name}","us":0}}],"end_us":1000,'
                    '"end":"failed"}\n',
                )

    def test_many_chords_ending_every_way_write_one_line_each_in_order(self) -> None:
        expected: list[str] = []
        for _ in range(ROUNDS):
            for ending, (words, act) in REPEATABLE_ENDINGS.items():
                _ = act(self.kitty)
                expected.extend(words)
                self.assertEqual(self.kitty.stack, [], ending)

        lines = lines_of(self.log)
        self.assertEqual([line["end"] for line in lines], expected)
        starts = [start for line in lines if isinstance(start := line["start_ns"], int)]
        self.assertEqual(starts, sorted(set(starts)), "each chord's press later than the one before")
        self.assertEqual(len(starts), len(lines))

    def test_a_trace_log_that_cannot_be_appended_to_is_named_in_kittys_log_and_the_chord_still_ends(self) -> None:
        self.log.mkdir()  # a directory where the log would be
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            self.kitty.press()
            self.kitty.type("z")

        self.assertIn(f"Leader chord: cannot append to the trace log {self.log}: ", stderr.getvalue())
        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])
        self.assertEqual((self.kitty.stack, self.kitty.boss.errors), ([], []))

    def test_a_fifo_at_the_log_path_that_nobody_reads_is_named_in_kittys_log_without_waiting(self) -> None:
        os.mkfifo(self.log)  # opened for writing without O_NONBLOCK, it would wait for a reader forever
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            self.kitty.press()
            self.kitty.type("z")

        self.assertIn(f"Leader chord: cannot append to the trace log {self.log}: ", stderr.getvalue())
        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])
        self.assertEqual((self.kitty.stack, self.kitty.boss.errors), ([], []))

    def test_a_broken_stderr_as_the_log_fails_loses_the_line_and_leaves_the_chord_unharmed(self) -> None:
        self.log.mkdir()  # a directory where the log would be
        broken = mock.Mock()
        broken.write.side_effect = BrokenPipeError(errno.EPIPE, "Broken pipe")

        with contextlib.redirect_stderr(broken):
            self.kitty.press()
            self.kitty.type("z")

        broken.write.assert_called()
        self.assertEqual(self.kitty.boss.ran, [("close_window", self.kitty.target)])
        self.assertEqual((self.kitty.stack, self.kitty.boss.errors), ([], []))


if __name__ == "__main__":
    unittest.main()

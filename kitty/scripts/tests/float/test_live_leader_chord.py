"""Live Leader chord tests: ctrl+space typed into a private kitty, the launcher's mode reading the keys after it.

The private kitty runs this checkout's ctrl+space map from kitty.conf, pointed at a copy of
kittens/ beside a link to this checkout's scripts/ (which_key_live.checkout_copy), its Chord spec ending in test
chords. Keys go through kitty's own key dispatch, handed to it in kitty's process with no pause between them
(KittyInstance.dispatch_keys): a keyboard mode never sees text written to a terminal. A test chord's leaf is a no-UI
kitten logging its key and the window it ran against. Runs only with WHICH_KEY_LIVE=1 in a Wayland session.

A focus loss of the Target window ends a chord, and other private kitties come and go on the same session: a test
makes each focus change in kitty's process in the turn of its keys (FocusChange), and one that keeps a chord pending
from one turn to the next first drops the compositor's focus callbacks (HELD), so no other app taking focus between
the turns ends it.

The private kitty runs with a home of its own (picker_live.private_session_home), so whether the user installed
`kitty-which-key` never matters: its ~/.local/bin holds the user's `kitty-picker`, if installed, and the Which-key
popup's binary only for the popup's own tests, which link this checkout's release build (run.sh builds it with
WHICH_KEY_LIVE=1; skipped without it). Every other test runs with no binary to find, so the first chord still
pending on the turn after the press, in each private kitty, ends with kitty's error window naming it: a test that
keeps a chord pending past the press's own turn links the build, or makes the change it needs mid-chord in the
press's turn (Write, Action), unless it means to see that error.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import sys
import tempfile
import time
import unittest
from collections.abc import Callable, Set
from pathlib import Path
from typing import ClassVar, Final, cast
from unittest import mock

from float_probe import Probe
from kitty_float.host import FLOAT_MARK
from kitty_float.protocol import BOX_VAR, BoxSize
from kitty_float.spawn import INSTALL, INSTALL_DIR_IN_HOME, READY_FD
from kitty_remote.live_testing import (
    ALT,
    CTRL,
    FUNCTIONAL_KEYS,
    QUIET_S,
    SHIFT,
    Action,
    FocusChange,
    KeyPress,
    KeysHandled,
    Pause,
    Step,
    Write,
    foreground,
    poll,
    settled,
    shell_runs,
    shows,
    type_text,
    wait_until,
    window_cwd,
)
from leader_chord.level import REPORT_VAR, VERSION
from leader_chord.popup import BINARY as WHICH_KEY_BINARY
from leader_chord.trace import TRACE_LOG
from picker_live import KITTEN as PICKER_KITTEN
from picker_live import MARKER, RUNTIME_DIR, TracedKitty, number, open_picker, trace_lines
from pickers.commands import TITLE as COMMAND_PALETTE
from pickers.json_object import JsonObject
from pickers.launcher import TRACE_LOG as PICKER_TRACE_LOG
from pickers.windows import TITLE as WINDOW_PICKER
from pickers.workspaces import TITLE as WORKSPACE_PICKER
from text_cells import cell_width
from which_key_live import (
    BROKEN_ERROR,
    DEMOTE_KITTEN,
    DEMOTE_KITTEN_NAME,
    ESCAPE,
    FOCUSED,
    FRAME_COLUMNS,
    GUTTER,
    HELD,
    LARGER_FONTS,
    LEADER,
    NEXT_TURN,
    POPUP_PART,
    POPUP_S,
    PREFIX,
    RECORDER,
    SEPARATOR,
    SMALLER_FONTS,
    WHICH_KEY_BUILD,
    DemoteKittenRequest,
    FloatWatch,
    LiveLeaderChordTestCase,
    PopupTestCase,
    assert_a_and_b_typed,
    bottom_right_box,
    builds,
    checkout_copy,
    column_major,
    copy_conf_line,
    counting_builds,
    directory_lookups,
    doctor_launcher_copy,
    error_window,
    keys_then_a_and_b,
    kitten_lines,
    kitty_fds,
    largest_box_of,
    launcher_copy,
    reporting,
    running,
    screen_at_rest,
    skip_unless_built,
    warm_up_conf_line,
    window_hooks,
    window_showing,
    with_chord_action,
    with_chord_entries,
    with_chords,
)

BACKSPACE: Final = KeyPress(FUNCTIONAL_KEYS["backspace"])
LEFT_SHIFT: Final = KeyPress(FUNCTIONAL_KEYS["left_shift"])
LEFT_CONTROL: Final = KeyPress(FUNCTIONAL_KEYS["left_control"], mods=CTRL)
UP: Final = KeyPress(FUNCTIONAL_KEYS["up"])
"""Up: a key that types no text, which neither the Chord spec nor kitty.conf's root shortcuts use."""
TYPO: Final = KeyPress.typing(";")
"""A text key neither the Chord spec nor the test chords use."""
BELOW_THE_ROOT: Final = KeyPress.typing("E")
"""shift+e, a test chord key bound only under the test prefix `u`."""
PAST_THE_WAIT: Final = Pause(0.5)
"""A pause after a chord's last key, many turns of kitty's main loop past the turn after it, ending the keys handed
to kitty: the wait falls due before it ends, so KeysHandled.started holds what the wait's end started. A real pause,
not NEXT_TURN (see there)."""


class RootLeafTest(LiveLeaderChordTestCase):
    def test_keys_handed_straight_after_the_press_are_read_in_order_and_only_the_one_after_the_leaf_reaches_the_program(
        self,
    ) -> None:
        target, received = self.recorder_pane()

        # x is a root chord key (close_tab): it reaches the program only once the mode is off kitty's stack.
        presses = [LEADER, KeyPress.typing("z"), KeyPress.typing("x"), LEADER, KeyPress.typing("y")]
        windows = self.kitty.window_ids()
        started = self.kitty.dispatch_keys(presses)

        self.assertEqual(self.leaves(), [("z", target), ("y", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertEqual(started, frozenset())
        self.assertEqual(self.kitty.window_ids(), windows)
        self.assertLogClean(self.kitty)

    def test_a_leaf_whose_action_is_an_alias_runs_expanded(self) -> None:
        (target,) = self.kitty.window_ids()

        self.kitty.dispatch_keys([LEADER, KeyPress.typing("e")])

        self.assertEqual(self.leaves(), [("alias", target)])
        self.assertLogClean(self.kitty)


class EndingTest(LiveLeaderChordTestCase):
    def test_esc_backspace_at_the_root_and_each_leader_key_end_the_chord_and_the_next_key_reaches_the_program(
        self,
    ) -> None:
        _, received = self.recorder_pane()
        windows = self.kitty.window_ids()

        # x is a root chord key (close_tab): it reaches the program only once the mode is off kitty's stack.
        for count, ending in enumerate((ESCAPE, BACKSPACE, LEADER), start=1):
            with self.subTest(ending=ending):
                started = self.kitty.dispatch_keys([LEADER, ending, KeyPress.typing("x")])

                self.assertEqual(settled(received.read_bytes, QUIET_S), b"x" * count)
                self.assertEqual(self.leaves(), [])
                self.assertEqual(started, frozenset())
                self.assertEqual(self.kitty.window_ids(), windows)
        self.assertLogClean(self.kitty)

    def test_the_leader_key_toggles_the_chord(self) -> None:
        target, received = self.recorder_pane()

        self.kitty.dispatch_keys([LEADER, LEADER, LEADER, KeyPress.typing("z"), KeyPress.typing("x")])

        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertLogClean(self.kitty)


class TypoTest(LiveLeaderChordTestCase):
    def test_a_text_key_the_chord_spec_does_not_use_is_ignored(self) -> None:
        self.assertIgnoredAndChordStillPending(TYPO)

    def test_a_chord_key_used_only_at_another_level_is_ignored_at_the_root(self) -> None:
        self.assertIgnoredAndChordStillPending(BELOW_THE_ROOT)

    def test_a_bare_modifier_press_leaves_the_chord_pending(self) -> None:
        self.assertIgnoredAndChordStillPending(LEFT_SHIFT, LEFT_CONTROL)


class NestedChordTest(LiveLeaderChordTestCase):
    def test_backspace_after_a_prefix_returns_to_the_root_where_a_root_leaf_runs_and_the_prefixs_leaves_do_not(
        self,
    ) -> None:
        # E (below `u` only) is a typo once back at the root; x reaches the program only once the mode is off.
        self.assertIgnoredAndChordStillPending(PREFIX, BACKSPACE, BELOW_THE_ROOT)

    def test_shifted_and_named_keys_below_a_prefix_run_their_chords_and_not_the_roots(self) -> None:
        (target,) = self.kitty.window_ids()
        windows = self.kitty.window_ids()

        started = frozenset[int]()
        for typed in ("E", "|", "/"):  # `|` is typed as shift+\ and matches the chord key `bar`
            started |= self.kitty.dispatch_keys([LEADER, PREFIX, KeyPress.typing(typed)])

        self.assertEqual(self.leaves(), [("below", target), ("bar_below", target), ("slash_below", target)])
        self.assertEqual(started, frozenset())  # the root's `slash` would start nvim
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)  # the root's `bar` would split
        self.assertLogClean(self.kitty)


class FailingLeafTest(LiveLeaderChordTestCase):
    def test_a_leaf_that_raises_shows_its_error_in_kittys_error_window(self) -> None:
        shown = self.error_window_after(LEADER, KeyPress.typing("i"))

        self.assertIn(BROKEN_ERROR, shown)

    def test_a_leaf_kitty_runs_nothing_for_shows_in_kittys_error_window(self) -> None:
        shown = self.error_window_after(LEADER, KeyPress.typing("q"))

        self.assertIn("kitty ran nothing for `bogus_action`", shown)


class ChordSpecEditTest(LiveLeaderChordTestCase):
    def test_a_chord_added_or_moved_in_the_chord_spec_runs_on_the_next_press_with_kitty_left_running(self) -> None:
        (target,) = self.kitty.window_ids()
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])

        with_chords(self.spec, {"shift+u": f"kitten {self.leaf} U"})  # a key the Chord spec's root does not use
        with self.spec.open("a") as spec:  # y moves to b, a key the Chord spec's root does not use
            spec.write("\nnext(chord for chord in reversed(SPEC) if chord.get('key') == 'y')['key'] = 'b'\n")
        presses = [LEADER, KeyPress.typing("U"), LEADER, KeyPress.typing("b"), LEADER, KeyPress.typing("y")]
        started = self.kitty.dispatch_keys(presses)

        self.assertEqual(self.leaves(), [("z", target), ("U", target), ("y", target)])
        self.assertEqual(started, frozenset(), "no process started: nothing was built or rebuilt")
        self.assertFalse((self.kitty.config_dir / "cache" / "which_key").exists(), "a trie cache was written")
        self.assertLogClean(self.kitty)


class WarmUpTest(LiveLeaderChordTestCase):
    """The private kitty runs the warm-up watcher from the copy, as kitty.conf names it beside the map, and its Chord
    spec counts the launcher's builds (counting_builds)."""

    def more_conf(self) -> tuple[str, ...]:
        return (warm_up_conf_line(self.scratch),)

    def copy(self, root: Path) -> Path:
        spec = checkout_copy(root)
        counting_builds(spec, root / "builds.log")
        return spec

    def warmed_up(self) -> None:
        """Once the warm-up has built the mode, on kitty's main-loop turn after its first window."""
        self.assertTrue(
            wait_until(lambda: self.builds() == 1), f"no warm-up build; kitty's log:\n{self.kitty.log.read_text()}"
        )

    def builds(self) -> int:
        return builds(self.scratch / "builds.log")

    def test_the_first_press_after_kitty_starts_pushes_the_mode_the_warm_up_built(self) -> None:
        self.warmed_up()
        (target,) = self.kitty.window_ids()

        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])

        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(self.builds(), 1, "the press built the mode again")
        self.assertLogClean(self.kitty)

    def test_a_chord_spec_edited_after_the_warm_up_applies_on_the_next_press(self) -> None:
        self.warmed_up()
        (target,) = self.kitty.window_ids()

        with_chords(self.spec, {"shift+u": f"kitten {self.leaf} U"})  # a key the Chord spec's root does not use
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("U"), LEADER, KeyPress.typing("z")])

        self.assertEqual(self.leaves(), [("U", target), ("z", target)])
        self.assertEqual(self.builds(), 2, "the edit built the mode once more, at the next press")
        self.assertLogClean(self.kitty)


class UnreadableChordKeyTest(LiveLeaderChordTestCase):
    def test_the_chord_keys_the_mode_cannot_hold_are_named_in_kittys_error_window_and_the_other_chords_run(
        self,
    ) -> None:
        with_chords(self.spec, {"nonsense": f"kitten {self.leaf} nonsense", "esc": f"kitten {self.leaf} esc"})
        (target,) = self.kitty.window_ids()

        shown = self.error_window_after(LEADER, KeyPress.typing("z"))

        self.assertIn(
            "Left out of the Leader chord, every other chord runs: kitty reads no key named `nonsense`"
            " kitty reads the chord key `esc` as `escape`, which ends the chord",
            shown,
        )
        self.assertEqual(self.leaves(), [("z", target)])


class LauncherSourceChangeTest(LiveLeaderChordTestCase):
    def copy(self, root: Path) -> Path:
        return launcher_copy(root)

    def test_a_launcher_source_changing_mid_chord_cancels_the_chord_and_the_next_press_runs_the_new_source(
        self,
    ) -> None:
        received = self.scratch / "received"
        target = self.split(sys.executable, str(RECORDER), str(received))
        self.assertTrue(wait_until(received.exists), "the key recorder never started")
        loaded = self.scratch / "loaded"
        chords = self.scratch / "scripts" / "leader_chord" / "chords.py"
        changed = f"{chords.read_text()}\nwith open({str(loaded)!r}, 'a') as loaded:\n    loaded.write('loaded\\n')\n"

        # The source changes mid-chord in the turn of the keys, so no wait falls due between. z is held by the mode
        # the old copy pushed; x (close_tab) reaches the program only once the mode is off.
        self.kitty.dispatch_keys([FOCUSED, LEADER, Write(chords, changed), KeyPress.typing("z"), KeyPress.typing("x")])
        self.assertEqual(self.leaves(), [])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("y")])

        self.assertEqual(self.leaves(), [("y", target)])
        self.assertEqual(loaded.read_text(), "loaded\n", "the changed source loaded once, and the press ran on it")
        self.assertLogClean(self.kitty)


class KittenMovedTest(LiveLeaderChordTestCase):
    def copy(self, root: Path) -> Path:
        return launcher_copy(root)

    def test_a_kitten_moved_by_a_kitty_conf_reload_builds_the_mode_again_and_leaves_no_mode_on_kittys_stack(
        self,
    ) -> None:
        received = self.scratch / "received"
        target = self.split(sys.executable, str(RECORDER), str(received))
        self.assertTrue(wait_until(received.exists), "the key recorder never started")
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])

        kitten = self.scratch / "scripts" / "leader_chord_kitten.py"
        moved = kitten.rename(kitten.with_name("leader_chord_moved.py"))
        self.reload_kitty_conf(str(kitten), str(moved))
        # x is a root chord key (close_tab): it reaches the program only once no mode is left on kitty's stack.
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("y"), KeyPress.typing("x")])

        self.assertEqual(self.leaves(), [("z", target), ("y", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertLogClean(self.kitty)


CTRL_SHIFT_T: Final = KeyPress(ord("t"), ord("T"), CTRL | SHIFT)
"""kitty.conf's new-tab shortcut."""
ALT_H: Final = KeyPress(ord("h"), mods=ALT)
CTRL_SHIFT_P: Final = KeyPress(ord("p"), ord("P"), CTRL | SHIFT)
"""The first key of kitty's default multi-key kitten hints shortcuts (ctrl+shift+p > f, l, w, …)."""
"""kitty.conf's pane-navigation shortcut to the window on the left."""
CTRL_SHIFT_SEMICOLON: Final = KeyPress(ord(";"), ord(":"), CTRL | SHIFT)
"""kitty.conf's Command palette shortcut."""


class KittyShortcutTest(LiveLeaderChordTestCase):
    """kitty.conf's new-tab, pane-navigation and Command palette shortcuts in the private kitty, beside kitty's own,
    and its layouts, so a second pane opens on the right."""

    def more_conf(self) -> tuple[str, ...]:
        options = ("enabled_layouts", "map ctrl+shift+t", "map alt+h", "map ctrl+shift+;")
        return tuple(copy_conf_line(option, self.scratch) for option in options)

    def tabs(self) -> int:
        return sum(len(os_window["tabs"]) for os_window in self.kitty.ls())

    def test_a_new_tab_shortcut_mid_chord_ends_the_chord_and_opens_a_tab(self) -> None:
        tabs = self.tabs()
        (target,) = self.kitty.window_ids()
        before = window_hooks(self.kitty, target)

        # z, a root leaf, reaches the new tab's shell: the chord ended before the shortcut ran.
        self.kitty.dispatch_keys([LEADER, CTRL_SHIFT_T, KeyPress.typing("z")])

        self.assertTrue(wait_until(lambda: self.tabs() == tabs + 1), self.kitty.ls())
        self.assertEqual(settled(self.leaves, QUIET_S), [])
        # The chord ended once, through the shortcut: its hook went with it, before the new tab took focus.
        self.assertEqual(window_hooks(self.kitty, target), before)
        self.assertLogClean(self.kitty)

    def test_a_pane_navigation_shortcut_mid_chord_ends_the_chord_and_moves_to_the_pane_on_the_left(self) -> None:
        (left,) = self.kitty.window_ids()
        recorder, received = self.recorder_pane()
        before = window_hooks(self.kitty, recorder)

        # z, a root leaf, reaches the left pane's shell: neither the chord nor the right pane's program takes it.
        self.kitty.dispatch_keys([LEADER, ALT_H, KeyPress.typing("z")])

        self.assertTrue(wait_until(lambda: self.kitty.active_window() == left), self.kitty.ls())
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"")
        self.assertEqual(self.leaves(), [])
        # The chord ended once, through the shortcut: its hook went with it, before the left pane took focus.
        self.assertEqual(window_hooks(self.kitty, recorder), before)
        self.assertLogClean(self.kitty)

    def test_a_pickers_key_mid_chord_ends_the_chord_and_opens_the_picker_over_the_target_window(self) -> None:
        self.skip_without_the_pickers_binary()
        _target, other = self.two_panes()
        self.kitty.focus_os_window()  # the Command palette closes when kitty's OS window loses focus
        before = self.kitty.window_ids()

        self.kitty.dispatch_keys([LEADER, CTRL_SHIFT_SEMICOLON])

        palette = self.kitty.opened_since(before)
        assert palette is not None, f"the {COMMAND_PALETTE} never opened; kitty's log:\n{self.kitty.log.read_text()}"
        self.assertPaletteClosesItsTargetWindow(palette, other)
        self.assertLogClean(self.kitty)


SHORTCUT_ON_Z: Final = "map z launch --type=tab"
"""A kitty shortcut on `z`, a root leaf's key of the test chords: with no chord pending it opens a tab."""


class KittyShortcutOnAChordKeyTest(LiveLeaderChordTestCase):
    """A kitty shortcut on `z`, a root leaf's key of the test chords."""

    def more_conf(self) -> tuple[str, ...]:
        return (SHORTCUT_ON_Z,)

    def test_a_chord_key_that_is_also_a_kitty_shortcut_acts_as_the_chord_key(self) -> None:
        (target,) = self.kitty.window_ids()
        windows_before = self.kitty.window_ids()

        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])

        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows_before)
        self.kitty.dispatch_keys([KeyPress.typing("z")])  # with no chord pending, the shortcut opens its tab
        self.assertIsNotNone(self.kitty.opened_since(windows_before), "the kitty shortcut on z never ran")
        self.assertLogClean(self.kitty)


class PickerShortcutTestCase(LiveLeaderChordTestCase):
    """The Pickers' binary linked, and the Window picker's kitty shortcut (F9), the checkout's Pickers' kitten as
    open_picker runs it."""

    def setUp(self) -> None:
        self.skip_without_the_pickers_binary()
        super().setUp()

    def more_conf(self) -> tuple[str, ...]:
        return (f"map f9 kitten {PICKER_KITTEN} windows",)

    def assertPaletteGone(self, palette: int, windows: set[int]) -> None:
        self.assertPaletteRemoved(palette)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows - {palette})


class CommandPaletteGivesWayTest(PickerShortcutTestCase):
    """The launcher's key pressed in an open Command palette: the palette closes, handing its Target window back at
    once, and the chord takes that window. Keys handed in the press's own turn of kitty's main loop land while kitty
    has not yet removed the palette; a chord still pending on a later turn has the popup showing over the Target
    window, which PickerGivesWayToThePopupTest pins with the popup's binary built."""

    def copy(self, root: Path) -> Path:
        spec = checkout_copy(root)
        # The Chord spec's own palette chord names the live config's path; this one runs the copy's Pickers' kitten.
        with_chords(spec, {"p": f"kitten {root}/scripts/picker_kitten.py commands"})
        return spec

    def test_the_launchers_key_in_the_palette_closes_it_and_a_leaf_typed_at_once_runs_against_its_target_window(
        self,
    ) -> None:
        target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids()

        started = self.kitty.dispatch_keys([LEADER, TYPO, KeyPress.typing("z")])

        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(started, frozenset())
        self.assertPaletteGone(palette, windows)
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"", "a key reached the program underneath")
        self.kitty.dispatch_keys([KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x", "the chord left a mode on kitty's stack")
        self.assertLogClean(self.kitty)

    def test_the_palettes_chord_typed_at_once_only_closes_the_palette(self) -> None:
        _, _, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids()

        started = self.kitty.dispatch_keys([LEADER, KeyPress.typing("p")])

        self.assertEqual(started, frozenset(), "a second palette started its process")
        self.assertPaletteGone(palette, windows)
        self.assertLogClean(self.kitty)

    def assertKeysTypedAfterTheChordEndsReachTheTargetWindow(self, ending: KeyPress) -> int:
        """The Leader key pressed in the palette over the key recorder, then `ending`, which ends the chord in that
        turn, then a key in that turn and one on the next, both before kitty removed the palette: both reach the
        recorder's program (issue 34 of the which-key-rust PRD lost them to the dying palette). The recorder's pane,
        the Target window."""
        target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids()

        self.assertKeysTypedInItsTurnAndTheNextReach([LEADER, ending], palette, received)

        self.assertPaletteGone(palette, windows)
        self.assertLogClean(self.kitty)
        return target

    def test_keys_typed_in_a_leafs_turn_and_the_next_after_a_chord_pressed_in_the_palette_reach_the_target_window(
        self,
    ) -> None:
        target = self.assertKeysTypedAfterTheChordEndsReachTheTargetWindow(KeyPress.typing("z"))

        self.assertEqual(self.leaves(), [("z", target)])

    def test_keys_typed_in_escs_turn_and_the_next_after_a_chord_pressed_in_the_palette_reach_the_target_window(
        self,
    ) -> None:
        _ = self.assertKeysTypedAfterTheChordEndsReachTheTargetWindow(ESCAPE)

        self.assertEqual(self.leaves(), [])

    def test_another_pickers_shortcut_typed_at_once_opens_it_over_the_target_window_in_its_keys_call(self) -> None:
        """Another Picker's kitty shortcut typed right after the Leader key pressed in the palette, before kitty removed
        the palette: the chord ends and that Picker opens over the Target window in the shortcut's own call, since the
        press handed the Target window back."""
        target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids()

        handled = self.kitty.handle_keys([LEADER, F9])

        self.assertIn(palette, handled.windows[1], "kitty removed the palette before the shortcut")
        self.assertEqual(len(handled.started), 1, "the Window picker did not start in the shortcut's call")
        picker = window_showing(self, self.kitty, windows, WINDOW_PICKER)
        _ = self.assertFloatsOver(picker, target, "the Picker")
        self.assertPaletteGone(palette, windows | {picker})
        self.assertEqual(self.kitty.active_window(), picker)
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the Window picker stayed open")
        self.kitty.dispatch_keys([KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x", "the chord left a mode on kitty's stack")
        self.assertLogClean(self.kitty)


class PickerSwitchTest(PickerShortcutTestCase):
    """A Picker's kitty shortcut pressed in the Command palette, the kitten run against the palette, kitty's active
    window: the palette hands its Target window back at once, and another Picker's (F9, the Window picker) opens over
    that window in the key's own call, while the palette's own (F8) only closes it. Keys typed in that turn and the
    next, before kitty removed the palette, reach what is on top then; kitty's removal of the palette later reaches no
    window with a focus change."""

    def more_conf(self) -> tuple[str, ...]:
        return (*super().more_conf(), f"map f8 kitten {PICKER_KITTEN} commands")

    def heard_after(self, key: KeyPress, palette: int, target: int) -> tuple[KeysHandled, FloatWatch]:
        """`key` pressed in the palette over the Target window, DEMOTE_KITTEN watching the palette in its turn, then
        `a` in that turn and `b` on the next, both before kitty removed the palette (keys_then_a_and_b): what handing
        them to kitty did, and what the kitten logged once kitty removed the palette."""
        kitten = self.scratch / DEMOTE_KITTEN_NAME
        kitten.write_text(DEMOTE_KITTEN)
        out, request = DemoteKittenRequest(palette, target).write(self.scratch, 0)

        handled = keys_then_a_and_b(self, self.kitty, [key, Action(f"kitten {kitten} {request}")], palette)

        self.assertPaletteRemoved(palette)
        return handled, FloatWatch.read(kitten_lines(self, self.kitty, out, ("removed",)))

    def test_another_pickers_shortcut_opens_it_over_the_target_window_in_its_keys_call_and_keys_reach_it(
        self,
    ) -> None:
        target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids()

        handled, watch = self.heard_after(F9, palette, target)

        self.assertEqual(len(handled.started), 1, "the Window picker did not start in F9's call")
        picker = window_showing(self, self.kitty, windows, WINDOW_PICKER)
        self.assertEqual((watch.before["active"], watch.before["group"]), (picker, [palette, target, picker]))
        _ = self.assertFloatsOver(picker, target, "the Window picker")
        self.assertEqual((watch.removal["active"], watch.focus_at_removal()), (picker, []))
        self.assertEqual(self.kitty.active_window(), picker)
        assert_a_and_b_typed(self, self.kitty, picker)
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"", "a key reached the Target window's program")
        self.assertLogClean(self.kitty)

    def test_the_palettes_own_shortcut_closes_it_with_the_target_window_active_in_its_call_and_keys_reach_it(
        self,
    ) -> None:
        target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids()

        handled, watch = self.heard_after(F8, palette, target)

        self.assertEqual(handled.started, frozenset(), "a second palette started its process")
        self.assertEqual((watch.before["active"], watch.before["group"]), (target, [palette, target]))
        self.assertEqual((watch.removal["active"], watch.focus_at_removal()), (target, []))
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"ab")
        self.assertPaletteGone(palette, windows)
        self.assertEqual(self.kitty.active_window(), target)
        self.assertLogClean(self.kitty)


def every_ending(target: int, other: int) -> tuple[tuple[list[KeyPress | FocusChange], str], ...]:
    """The keys that end a pending chord every way kitty's key dispatch can, the Target window `target` and a pane
    `other` beside it, each with the word of the trace line it writes: z runs its leaf, the focus change comes back
    to the Target window."""
    return (
        ([KeyPress.typing("z")], "ran"),
        ([ESCAPE], "cancelled"),
        ([BACKSPACE], "cancelled"),
        ([LEADER], "cancelled"),
        ([PREFIX, BACKSPACE, ESCAPE], "cancelled"),
        ([FocusChange("pane", other), FocusChange("pane", target)], "cancelled"),
    )


class FocusLossTest(LiveLeaderChordTestCase):
    """The Target window losing focus ends the chord at once: a chord key `z` handed in the same turn as the focus
    change reaches the newly focused program, where a cancel waiting for a later turn would run its leaf. The Target
    window closing is pinned with the popup's binary built (PopupFocusLossTest): the popup opens before kitty removes
    it."""

    def test_a_click_on_another_pane_ends_the_chord_at_once_and_the_next_key_reaches_that_pane(self) -> None:
        _, recorder, received = self.target_beside_recorder()
        windows = self.kitty.window_ids()

        self.kitty.dispatch_keys([FOCUSED, LEADER, FocusChange("pane", recorder), KeyPress.typing("z")])

        self.assertEndedAndKeyReached(received, windows)

    def test_a_tab_switch_ends_the_chord_at_once_and_the_next_key_reaches_that_tabs_window(self) -> None:
        (target,) = self.kitty.window_ids()
        received = self.scratch / "received"
        self.kitty.action("launch", "--type=tab", sys.executable, str(RECORDER), str(received))
        self.assertTrue(wait_until(received.exists), "the key recorder never started")
        (recorder,) = self.kitty.window_ids() - {target}
        tab = self.kitty.tab_of(recorder)
        self.focus(target)
        windows = self.kitty.window_ids()

        self.kitty.dispatch_keys([FOCUSED, LEADER, FocusChange("tab", tab), KeyPress.typing("z")])

        self.assertEndedAndKeyReached(received, windows)

    def test_another_app_taking_focus_ends_the_chord_at_once(self) -> None:
        _, received = self.recorder_pane()
        windows = self.kitty.window_ids()

        # kitty, told another app took focus, no longer reads z as a chord key: the Target window's program gets it
        # here, where the other app would have had it.
        self.kitty.dispatch_keys([FOCUSED, LEADER, FocusChange("os_window", 0), KeyPress.typing("z"), FOCUSED])

        self.assertEndedAndKeyReached(received, windows)

    def test_a_focus_loss_part_way_through_a_multi_key_kitty_shortcut_leaves_no_mode_on_kittys_stack(self) -> None:
        target, recorder, received = self.target_beside_recorder()
        before = window_hooks(self.kitty, target)
        windows = self.kitty.window_ids()

        # f would complete ctrl+shift+p > f (kitten hints) had kitty's sequence mode stayed, and the chord's mode
        # would take it had the chord's: the newly focused program gets it only with kitty's stack empty.
        started = self.kitty.dispatch_keys(
            [FOCUSED, LEADER, CTRL_SHIFT_P, FocusChange("pane", recorder), KeyPress.typing("f")]
        )

        self.assertEqual(started, frozenset())
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"f")
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)
        self.assertEqual((self.leaves(), window_hooks(self.kitty, target)), ([], before))
        self.assertLogClean(self.kitty)

    def test_after_many_chords_ending_every_way_the_target_window_carries_nothing_left_over(self) -> None:
        target, recorder, _ = self.target_beside_recorder()
        before = window_hooks(self.kitty, target)
        rounds = 10

        for _ in range(rounds):
            for ending, _word in every_ending(target, recorder):
                self.kitty.dispatch_keys([FOCUSED, LEADER, *ending])
        windows = self.kitty.window_ids()
        self.kitty.dispatch_keys([FOCUSED, LEADER, KeyPress.typing("i")])  # a leaf raising: a failed key call
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() != windows), "no error window opened")

        self.assertEqual(window_hooks(self.kitty, target), before)
        self.assertEqual(self.leaves(), [("z", target)] * rounds)


class KittenArgumentsBrokenTest(LiveLeaderChordTestCase):
    """The launcher's copy, where the code the kitten hands its arguments to may break mid-chord."""

    def copy(self, root: Path) -> Path:
        return launcher_copy(root)

    def test_a_key_whose_kitten_arguments_fail_to_load_ends_the_mode_and_kittys_error_window_says_why(self) -> None:
        arguments = self.scratch / "scripts" / "leader_chord" / "kitten_arguments.py"
        intact = arguments.read_text()
        broken = Write(arguments, f"{intact}\nraise RuntimeError({BROKEN_ERROR!r})\n")

        # The file breaks mid-chord in the turn of the keys, so no wait falls due between.
        shown = self.error_window_after(FOCUSED, LEADER, broken, KeyPress.typing("z"))
        arguments.write_text(intact)
        # Had the mode stayed on kitty's stack, the Leader key would only end it, and y would reach a program.
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("y")])

        self.assertIn(BROKEN_ERROR, shown)
        self.assertEqual([key for key, _ in self.leaves()], ["y"])


CTRL_ALT_J: Final = KeyPress(ord("j"), mods=CTRL | ALT)
"""Unbound in kitty by default; the private kitty's kitty.conf maps it to a test leaf until a test removes the map."""
CTRL_ALT_K: Final = KeyPress(ord("k"), mods=CTRL | ALT)
"""Unbound in kitty by default, until a test maps it."""


class KittyConfReloadTest(LiveLeaderChordTestCase):
    """The private kitty's kitty.conf edited and read again (`load_config_file`), with automatic reload off, so that
    kitty reads it exactly where the test says."""

    def more_conf(self) -> tuple[str, ...]:
        return ("auto_reload_config -1", self.mapped())

    def mapped(self) -> str:
        """kitty.conf's map of ctrl+alt+j to a test leaf."""
        return f"map ctrl+alt+j kitten {self.leaf} removed"

    def test_a_shortcut_a_reload_added_pressed_mid_chord_ends_the_chord_and_runs_against_the_target_window(
        self,
    ) -> None:
        target, received = self.recorder_pane()
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])  # the mode is built before the reload
        self.reload_kitty_conf(self.mapped(), f"{self.mapped()}\nmap ctrl+alt+k kitten {self.leaf} added")
        windows = self.kitty.window_ids()

        # x is a root chord key (close_tab): it reaches the program only once the mode is off kitty's stack.
        started = self.kitty.dispatch_keys([LEADER, CTRL_ALT_K, KeyPress.typing("x")])

        self.assertEqual(self.leaves(), [("z", target), ("added", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertEqual(started, frozenset())
        self.assertEqual(self.kitty.window_ids(), windows)
        self.assertLogClean(self.kitty)

    def test_a_shortcut_a_reload_removed_pressed_mid_chord_is_ignored_and_the_chord_stays_pending(self) -> None:
        target, received = self.recorder_pane()
        self.kitty.dispatch_keys([LEADER, CTRL_ALT_J])  # its copy, made at the first build, runs
        self.assertEqual(self.leaves(), [("removed", target)])
        self.reload_kitty_conf(self.mapped(), "")
        windows = self.kitty.window_ids()

        started = self.kitty.dispatch_keys([LEADER, CTRL_ALT_J, KeyPress.typing("z"), KeyPress.typing("x")])

        self.assertEqual(self.leaves(), [("removed", target), ("z", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertEqual(started, frozenset())
        self.assertEqual(self.kitty.window_ids(), windows)
        self.assertLogClean(self.kitty)

    def test_a_reload_while_a_chord_is_pending_leaves_it_on_the_build_it_started_with(self) -> None:
        target, received = self.recorder_pane()
        self.edit_kitty_conf(self.mapped(), f"{self.mapped()}\nmap ctrl+alt+k kitten {self.leaf} added")

        # kitty reads kitty.conf mid-chord, an action and not a key, in the turn of the keys, so no wait falls due
        # between. ctrl+alt+k, unknown to the mode the chord started with, is ignored: z runs and only x reaches the
        # program.
        reload = Action("load_config_file")
        self.kitty.dispatch_keys([FOCUSED, LEADER, reload, CTRL_ALT_K, KeyPress.typing("z"), KeyPress.typing("x")])
        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.kitty.dispatch_keys([LEADER, CTRL_ALT_K])

        self.assertEqual(self.leaves(), [("z", target), ("added", target)])
        self.assertLogClean(self.kitty)


PICKER_LINE: Final = (
    "title",
    "rows",
    "start_ns",
    "build_us",
    "launcher_us",
    "spawn_us",
    "wait_us",
    "exec_to_frame_us",
    "first_frame_us",
    "keys_us",
    "end",
)
"""The Picker's trace line, its parts in order (crates/picker/src/trace.rs)."""


def heard(line: JsonObject) -> list[JsonObject]:
    """The keys a chord's trace line says the launcher heard, in order."""
    keys = line["keys"]
    assert isinstance(keys, list), line
    items = cast("list[object]", keys)
    whole = [key for key in items if isinstance(key, JsonObject)]
    assert len(whole) == len(items), line
    return whole


class TracedChordTestCase(LiveLeaderChordTestCase):
    """A private kitty started with KITTY_PICKER_TRACE=1, the Picker's switch, its $XDG_RUNTIME_DIR its own."""

    kitty_class = TracedKitty

    def log(self, name: str = TRACE_LOG) -> Path:
        return self.kitty.config_dir / RUNTIME_DIR / name

    def trace(self, count: int, log_name: str = TRACE_LOG) -> list[JsonObject]:
        """The trace log's lines, once it holds `count`."""
        log = self.log(log_name)
        lines = poll(lambda: found if len(found := trace_lines(log)) >= count else None)
        assert lines is not None, f"{log} holds {trace_lines(log)}"
        return lines

    def assertErrorWindowNames(self, windows: Set[int], *says: str) -> tuple[int, str]:
        """kitty's error window for a failed Which-key popup, opened since `windows`, once it says each of `says`,
        names the binary's path and the install command and shows no traceback prompt, with no `kitty-which-key` left
        and no other window opened; its id and what it shows."""
        error, text = error_window(self.kitty, windows, POPUP_S)
        # Compared with no whitespace: a long line wraps in the window.
        for named in (*says, str(self.popup_binary_in_home), INSTALL):
            self.assertIn("".join(named.split()), "".join(text.split()), text)
        self.assertNotIn("traceback", text)
        self.assertTrue(wait_until(lambda: running(WHICH_KEY_BUILD) == [], POPUP_S), "kitty-which-key still runs")
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows | {error}, "a window beside the error's")
        return error, text

    @property
    def popup_binary_in_home(self) -> Path:
        """Where the private kitty looks for the Which-key popup's binary."""
        return self.home / INSTALL_DIR_IN_HOME / WHICH_KEY_BINARY.name

    def assertFirstErrorEndsTheChord(self, first_error: Callable[..., tuple[int, str]]) -> None:
        """`first_error` (the class's error_window_at_the_waits_end), the chord pending at the root on the turn after
        the press, shows the popup's failure: the chord ends, failed, with no hook left on the Target window; once its
        error window closed, `x` (a root chord key, close_tab) reaches the Target window's program, so no mode is left
        on kitty's stack; nothing ran and the log is clean."""
        target, received = self.recorder_pane()
        hooks = window_hooks(self.kitty, target)

        error, _ = first_error(HELD, FOCUSED, LEADER)

        self.assertEqual(window_hooks(self.kitty, target), hooks, "a hook left on the Target window")
        self.assertEqual([line["end"] for line in self.trace(1)], ["failed"])
        self.close_error_window(error)
        self.kitty.dispatch_keys([KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertEqual(self.leaves(), [])
        self.assertLogClean(self.kitty)

    def assertChordTypedInThePresssOwnTurnRuns(self) -> None:
        """A chord whose keys all come in the press's own turn runs its leaf against the Target window, with no
        process started and no window opened, though the popup could not open: the trace ends ran, the log clean."""
        target, _ = self.recorder_pane()
        windows = self.kitty.window_ids()

        handled = self.kitty.handle_keys([FOCUSED, LEADER, KeyPress.typing("z"), PAST_THE_WAIT])

        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(handled.started, frozenset())
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)
        self.assertEqual([line["end"] for line in self.trace(1)], ["ran"])
        self.assertLogClean(self.kitty)

    def assertLaterPendingChordsRunWithNothingOpened(self, first_error: Callable[..., tuple[int, str]]) -> None:
        """After `first_error` (the class's error_window_at_the_waits_end), pending at the root on the turn after the
        press, showed the popup's failure and its error window closed: a chord still pending past the wait's end at
        the root, then one still pending past it below the test prefix `u`, each starts no process and opens no
        window, and stays pending, its leaf, typed on a later turn, running against the Target window; the trace ends
        failed, ran, ran, with the log clean."""
        target, _ = self.recorder_pane()
        error, _ = first_error(HELD, FOCUSED, LEADER)
        self.close_error_window(error)

        for presses, leaf in (((LEADER,), KeyPress.typing("z")), ((LEADER, PREFIX), BELOW_THE_ROOT)):
            windows = self.kitty.window_ids()

            handled = self.kitty.handle_keys([HELD, FOCUSED, *presses, PAST_THE_WAIT])

            self.assertEqual(handled.started, frozenset(), "a process started")
            self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows, "a window opened")
            self.assertEqual(self.kitty.dispatch_keys([FOCUSED, leaf]), frozenset(), "the leaf started a process")
        self.assertEqual(self.leaves(), [("z", target), ("below", target)])
        self.assertEqual([line["end"] for line in self.trace(3)], ["failed", "ran", "ran"])
        self.assertLogClean(self.kitty)


CHORD_LINE: Final = ("start_ns", "press", "keys", "end_us", "end")
"""A chord's trace line, its parts in order, before the popup was traced (issue 09): a chord that shows no popup."""


class ChordTraceTest(TracedChordTestCase):
    """A chord's trace line, and the Picker's beside it."""

    def test_a_chord_appends_one_line_with_the_press_each_key_and_the_ending_times_in_order(self) -> None:
        (target,) = self.kitty.window_ids()

        handled = self.kitty.handle_keys([FOCUSED, LEADER, PREFIX, BELOW_THE_ROOT])
        after = time.monotonic_ns()

        (line,) = self.trace(1)
        self.assertEqual(self.leaves(), [("below", target)])
        self.assertEqual(
            tuple(line), CHORD_LINE, "typed in the press's own turn: the line it wrote before the popup's trace"
        )
        self.assertEqual((line["press"], line["end"]), (True, "ran"))
        keys = heard(line)
        self.assertEqual([key["key"] for key in keys], ["u", "shift+e"])
        start = number(line, "start_ns")
        stamps = [start + number(key, "us") * 1_000 for key in keys]
        ended = start + number(line, "end_us") * 1_000
        self.assertLessEqual(handled.pressed * 1e9, start, "the press handled after the keys were handed to kitty")
        self.assertLess(start, stamps[0], "the first key handled after the press")
        self.assertEqual([start, *stamps, ended], sorted([start, *stamps, ended]), line)
        self.assertLessEqual(ended, after)
        self.assertEqual(settled(lambda: len(trace_lines(self.log())), QUIET_S), 1, "one line per chord")
        self.assertFalse(self.log(PICKER_TRACE_LOG).exists())
        self.assertLogClean(self.kitty)

    def test_each_ending_appends_a_line_with_its_own_word(self) -> None:
        target, other = self.two_panes()
        endings = (*every_ending(target, other), ([KeyPress.typing("q")], "failed"))  # bogus_action: kitty runs nothing

        for ending, _word in endings:
            self.kitty.dispatch_keys([FOCUSED, LEADER, *ending])

        lines = self.trace(len(endings))
        self.assertEqual([line["end"] for line in lines], [word for _keys, word in endings])
        starts = [number(line, "start_ns") for line in lines]
        self.assertEqual(starts, sorted(set(starts)))
        self.assertEqual(self.leaves(), [("z", target)])

    def test_one_switch_traces_the_pickers_open_too_its_line_unchanged_in_its_own_log(self) -> None:
        self.skip_without_the_pickers_binary()
        self.kitty.dispatch_keys([FOCUSED, LEADER, KeyPress.typing("z")])
        palette = open_picker(self, self.kitty, "commands")

        self.kitty.press("escape", palette)

        (picker_line,) = self.trace(1, PICKER_TRACE_LOG)
        (chord_line,) = self.trace(1)
        self.assertEqual(tuple(picker_line), PICKER_LINE)
        self.assertEqual((picker_line["title"], picker_line["end"]), (COMMAND_PALETTE, "close"))
        self.assertEqual(chord_line["end"], "ran")
        self.assertLess(number(chord_line, "start_ns"), number(picker_line, "start_ns"))


class PopupTraceTest(TracedChordTestCase):
    """A traced chord's line, the Which-key popup's binary this checkout's release build."""

    which_key = WHICH_KEY_BUILD

    def test_a_chord_whose_popup_shows_writes_one_line_with_the_waits_end_the_binarys_start_and_first_frame_in_order(
        self,
    ) -> None:
        (target,) = self.kitty.window_ids()
        popup = self.open_popup()
        shown = time.monotonic_ns()

        def reported() -> bool:
            window = self.kitty.window(popup)
            return window is not None and REPORT_VAR in window["user_vars"]

        self.assertTrue(wait_until(reported, POPUP_S), "the binary never reported")

        self.kitty.dispatch_keys([KeyPress.typing("z")])

        (line,) = self.trace(1)
        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(tuple(line), ("start_ns", "press", "keys", "popup", "end_us", "end"))
        self.assertEqual(line["end"], "ran")
        stamps = line["popup"]
        assert isinstance(stamps, JsonObject), line
        self.assertEqual(tuple(stamps), POPUP_PART)
        start = number(line, "start_ns")
        wait_ended, asked, started, ready, first_frame = (
            start + number(stamps, name) * 1_000
            for name in ("wait_ended_us", "asked_us", "started_us", "ready_us", "first_frame_us")
        )
        ended = start + number(line, "end_us") * 1_000
        self.assertLess(start, wait_ended, line)
        self.assertLessEqual(wait_ended, asked, line)
        # Strict: kitty starts the binary only after the launcher asked for its overlay (a spawn and exec take well
        # over 0.1 ms; measured at least 12 ms). A binary stamping another clock, or this one in another unit,
        # saturates to `asked_us` or lands after the test saw the popup.
        self.assertGreaterEqual(started - asked, 100_000, f"the binary started under 0.1 ms after it was asked: {line}")
        self.assertLessEqual(started, ready, line)
        self.assertLess(ready, first_frame, line)
        self.assertLessEqual(first_frame, shown, "the first frame stamped after the popup showed")
        self.assertLess(first_frame, ended, line)
        to_frame = number(stamps, "first_frame_us") - number(stamps, "wait_ended_us")
        print(
            f"\nthe wait's end to the first frame, read off the chord's line: {to_frame} µs; line: {json.dumps(line)}"
        )
        self.assertEqual(settled(lambda: len(trace_lines(self.log())), QUIET_S), 1, "one line per chord")
        self.assertLogClean(self.kitty)


class UntracedPopupTest(LiveLeaderChordTestCase):
    """The Which-key popup's binary, this checkout's release build, in a kitty with the trace off."""

    which_key = WHICH_KEY_BUILD

    def test_with_the_trace_off_the_binary_is_started_without_the_trace_stamp(self) -> None:
        popup = self.open_popup()

        (pid,) = running(WHICH_KEY_BUILD)
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[:-1]
        self.assertEqual([Path(os.fsdecode(arg)).name for arg in command], [WHICH_KEY_BINARY.name], command)
        self.close(popup)


SCREEN_READS: Final = 5
"""How many times a screen and a probe of it are read again when the compositor re-tiles kitty between the two."""


class PopupTest(PopupTestCase):
    def test_the_popup_shows_the_root_level_framed_at_the_bottom_right_of_the_tab_area(self) -> None:
        first, second = self.two_panes()
        self.kitty.settle()
        second_size = self.kitty.size(second)

        popup = self.open_popup()

        screen = self.boxed(popup)
        self.assertAtTheBottomRightOfTheTabArea(popup, first)
        self.assertEqual(self.kitty.size(second), second_size, "the other pane is as it was")
        self.assertTrue(screen[0].startswith("╭─ which-key ") and screen[0].endswith("╮"), screen)
        self.assertGreaterEqual(len(screen) - 2, 5, "the first lines show, cropped to the box")
        self.assertEqual(len(self.kitty.window_ids()), 3)

    def test_the_root_level_shows_its_section_headers_in_declared_order_each_over_its_rows(self) -> None:
        popup = self.open_popup()

        _, *body, _ = self.boxed(popup)
        cells = column_major([line[2:-2] for line in body])
        sections = self.root_sections()
        headers = [section.header for section in sections if section.header is not None]
        shown_headers = [cell for cell in cells if cell in headers]
        self.assertEqual(shown_headers, headers[: len(shown_headers)])
        for header in shown_headers:
            (section,) = (section for section in sections if section.header == header)
            first = min(section.rows, key=lambda row: row.group)
            after = cells[cells.index(header) + 1 :][:1]
            self.assertIn(after, ([f"+{first.key}" if first.group else first.key], ["…"], []), f"{header}: {body}")
        if len(shown_headers) < 2:
            # A tiling compositor may give the private kitty less than it asks for: an error naming it, not a fail.
            raise RuntimeError(f"the compositor gave the box {len(body)} content lines: {self.kitty.ls()}")

    def test_esc_closes_the_popup_leaving_the_screen_under_it_clean_and_no_kitty_which_key_running(self) -> None:
        (target,) = self.kitty.window_ids()
        before = screen_at_rest(self.kitty, target)
        popup = self.open_popup()
        window = self.kitty.window(popup)
        assert window is not None
        self.assertEqual(running(WHICH_KEY_BUILD), [window["pid"]])

        self.close(popup)

        self.assertEqual(screen_at_rest(self.kitty, target), before)
        self.assertEqual(self.kitty.window_ids(), {target})
        self.assertLogClean(self.kitty)

    def test_a_root_leaf_typed_in_the_presss_own_turn_runs_opens_no_window_and_starts_no_process(self) -> None:
        # The windows settle for QUIET_S, many turns after the press: a wait the leaf left running would open the popup.
        self.assertLeafRunsAgainstTheFocusedWindow("z", KeyPress.typing("z"))

        self.assertEqual(running(WHICH_KEY_BUILD), [])

    def test_a_prefix_chord_typed_in_the_presss_own_turn_runs_opens_no_window_and_starts_no_process(self) -> None:
        # g starts the wait again in the press's own turn and o, in that turn too, ends the chord, cancelling it.
        self.assertLeafRunsAgainstTheFocusedWindow("g_o", KeyPress.typing("g"), KeyPress.typing("o"))

        self.assertEqual(running(WHICH_KEY_BUILD), [])

    def test_a_prefix_typed_in_the_presss_own_turn_shows_that_prefixs_level_on_the_next_turn(self) -> None:
        windows = self.kitty.window_ids()

        # u starts the wait again in the press's own turn, so the popup opens on the turn after, at u's level.
        popup = self.open_prefix_popup()

        self.assertTrue(shows(self.kitty, popup, "slash below"), "the rows are the prefix's level")
        window = self.kitty.window(popup)
        assert window is not None
        # Once shown, a key the chord stays pending on neither hides the popup nor starts a second one.
        self.kitty.dispatch_keys([BACKSPACE])
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows | {popup})
        self.assertEqual(running(WHICH_KEY_BUILD), [window["pid"]])
        self.close(popup)
        self.assertLogClean(self.kitty)

    def test_the_mode_stays_on_kittys_stack_between_a_chords_keys_on_later_turns_and_is_off_after_its_leaf(
        self,
    ) -> None:
        target, received = self.recorder_pane()
        windows = self.kitty.window_ids()
        popup = self.open_popup()

        # Each call below runs in a later turn of kitty's main loop: the mode outlives the press's turn and the
        # prefix's. x is a chord key, unbound below `u`: the mode takes it, so only the second x, after the leaf,
        # reaches the program.
        x = KeyPress.typing("x")
        _ = self.redrawn(popup, "╭─ which-key u ", PREFIX)
        self.kitty.dispatch_keys([x])
        self.kitty.dispatch_keys([BELOW_THE_ROOT, x])

        self.assertEqual(self.leaves(), [("below", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertPopupGone(popup)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)
        self.assertLogClean(self.kitty)


class PopupDirectoryTest(PopupTestCase):
    """The Which-key popup opens with no directory looked up for it (issue 33)."""

    def setUp(self) -> None:
        # A float asked to open in a `kitten ssh` pane's directory runs `ssh` from kitty's PATH (`FindExe` searches
        # PATH first, kitty's tools/utils/which.go:52-62): this `ssh` notes its arguments and exits, so no test here
        # reaches a host, even when a change makes the popup ask for that directory again.
        no_ssh = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="no-ssh-")))
        self.ssh_calls = no_ssh / "calls"
        self.ssh_calls.touch()
        ssh = no_ssh / "ssh"
        ssh.write_text(f"#!/bin/sh\necho \"$*\" >> '{self.ssh_calls}'\nexit 255\n")
        ssh.chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{no_ssh}{os.pathsep}{os.environ['PATH']}"}))
        super().setUp()

    def directory(self, window_id: int) -> Path:
        """The working directory of the process kitty started in window `window_id`, as `ls` reads it."""
        window = self.kitty.window(window_id)
        assert window is not None, f"window {window_id} is gone: {self.kitty.ls()}"
        return Path(window_cwd(window))

    def faked_kitten_ssh(self, window_id: int) -> None:
        """The shell of window `window_id` running what kitty takes for `kitten ssh` (a `cat` named `kitten`, blocked
        on a FIFO named `ssh`) after reporting a directory, as kitty's ssh kitten does. The FIFO is unblocked on
        cleanup."""
        fifo_dir = self.scratch / "kitten-ssh"
        fifo_dir.mkdir()
        os.mkfifo(fifo_dir / "ssh")
        self.addCleanup(self.unblock, fifo_dir / "ssh")
        command = f"cd {fifo_dir}; {reporting(self.scratch.resolve())}; bash -c 'exec -a kitten cat ssh'"
        self.assertTrue(
            shell_runs(self.kitty, window_id, command, ["kitten", "ssh"]), foreground(self.kitty, window_id)
        )

    @staticmethod
    def unblock(fifo: Path) -> None:
        with contextlib.suppress(OSError):  # no reader left
            os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))

    def test_the_popup_opens_with_no_proc_scan_for_a_directory(self) -> None:
        (target,) = self.kitty.window_ids()
        # The Target window kitty's lookup costs most for: it reports a directory and runs a program.
        command = f"{reporting(Path('/tmp'))}; sleep 1000"
        self.assertTrue(shell_runs(self.kitty, target, command, ["sleep", "1000"]), foreground(self.kitty, target))

        before = directory_lookups(self.kitty)
        popup = self.open_popup()
        for_the_popup = directory_lookups(self.kitty) - before
        self.close(popup)

        self.assertEqual(for_the_popup, 0)
        self.assertLogClean(self.kitty)

    def test_over_a_kitten_ssh_pane_the_popup_opens_and_a_leaf_runs(self) -> None:
        (target,) = self.kitty.window_ids()
        self.faked_kitten_ssh(target)
        windows = self.kitty.window_ids()

        popup = self.open_popup()
        window = self.kitty.window(popup)
        assert window is not None, f"the popup's window {popup} is gone"
        self.assertEqual(running(WHICH_KEY_BUILD), [window["pid"]], "kitty started the binary, not `kitten ssh`")
        self.kitty.dispatch_keys([KeyPress.typing("z")])

        self.assertPopupGone(popup)
        self.assertTrue(wait_until(lambda: self.leaves() != []), "the leaf never ran")
        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows, "no error window")
        self.assertEqual(self.ssh_calls.read_text(), "", "kitty ran `ssh` for the popup")
        self.assertLogClean(self.kitty)

    def target_in_a_directory_of_its_own(self) -> tuple[Path, Path]:
        """The Target window's shell moved into a fresh directory; that directory and kitty's, which differ."""
        (target,) = self.kitty.window_ids()
        directory = (self.scratch / "target-window").resolve()
        directory.mkdir()
        self.kitty.send_text(f"cd {directory}\r", target)
        self.assertTrue(wait_until(lambda: self.directory(target) == directory), self.directory(target))
        # kitty runs in this test's directory: KittyInstance.running starts it with none of its own, and kitty changes
        # directory only when its own is gone (kitty/main.py:612-617).
        kittys = Path.cwd()
        self.assertNotEqual(kittys, directory)
        return directory, kittys

    def test_the_popup_opens_in_kittys_directory_not_the_target_windows(self) -> None:
        _directory, kittys = self.target_in_a_directory_of_its_own()

        popup = self.open_popup()
        popup_directory = self.directory(popup)
        self.close(popup)

        self.assertEqual(popup_directory, kittys)
        self.assertLogClean(self.kitty)

    def test_the_window_picker_opens_in_kittys_directory_not_the_target_windows(self) -> None:
        self.skip_without_the_pickers_binary()
        _directory, kittys = self.target_in_a_directory_of_its_own()

        picker = open_picker(self, self.kitty, "windows")
        picker_directory = self.directory(picker)
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: self.kitty.window(picker) is None), "the Window picker stayed open")

        self.assertEqual(picker_directory, kittys)
        self.assertLogClean(self.kitty)


class TypoBellTest(PopupTestCase):
    """A typo of either kind, a chord key used only at another level (`E`) or a key the Chord spec uses nowhere (`;`),
    rings the bell once the popup shows, and is silent before: kitty's bell calls counted
    (KittyInstance.bells; every private kitty has the audio bell off). The Target window runs the key recorder."""

    def popup_over_recorder(self) -> tuple[int, Path, int]:
        """The key recorder's pane, the Target window, with the popup showing over it and kitty's bells counted from
        here; the file its received bytes go to; the popup's window."""
        target, received = self.recorder_pane()
        self.assertEqual(self.kitty.bells(), 0)
        return target, received, self.open_popup()

    def assertRingsOnceWithThePopupAsItWas(self, press: KeyPress, popup: int, received: Path) -> None:
        """`press` rings one bell, leaves the popup's box, its process and its window as they were, and reaches no
        program."""
        screen = self.boxed(popup)
        processes = running(WHICH_KEY_BUILD)
        bells = self.kitty.bells()

        self.kitty.dispatch_keys([press])

        self.assertEqual(self.kitty.bells(), bells + 1)
        self.assertEqual(self.boxed(popup), screen)
        self.assertEqual((running(WHICH_KEY_BUILD), popup in self.kitty.window_ids()), (processes, True))
        self.assertEqual(received.read_bytes(), b"")

    def test_with_the_popup_showing_either_kind_rings_one_bell_reaches_no_program_and_the_chord_stays_pending(
        self,
    ) -> None:
        target, received, popup = self.popup_over_recorder()

        for press in (BELOW_THE_ROOT, TYPO):
            with self.subTest(typo=press.text):
                self.assertRingsOnceWithThePopupAsItWas(press, popup, received)

        self.kitty.dispatch_keys([KeyPress.typing("z")])  # runs at once, the Target window handed back
        self.assertPopupGone(popup)
        self.assertTrue(wait_until(lambda: self.leaves() == [("z", target)]), self.leaves())
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"")
        self.assertLogClean(self.kitty)

    def test_before_the_popup_shows_either_kind_is_silent_and_reaches_no_program_after_a_chord_whose_popup_rang(
        self,
    ) -> None:
        target, received, popup = self.popup_over_recorder()
        self.kitty.dispatch_keys([TYPO])
        self.assertEqual(self.kitty.bells(), 1, "the kept mode rang while the popup showed")
        self.close(popup)

        started = self.kitty.dispatch_keys(
            [LEADER, BELOW_THE_ROOT, TYPO, UP, KeyPress.typing("z"), KeyPress.typing("x")]
        )

        self.assertEqual(self.kitty.bells(), 1)
        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertEqual(started, frozenset())
        self.assertLogClean(self.kitty)

    def test_with_the_popup_showing_a_key_that_types_no_text_rings_too(self) -> None:
        _target, received, popup = self.popup_over_recorder()

        self.assertRingsOnceWithThePopupAsItWas(UP, popup, received)

        self.close(popup)
        self.assertLogClean(self.kitty)


class UntracedTest(LiveLeaderChordTestCase):
    def test_with_the_trace_off_a_chord_writes_no_trace_log(self) -> None:
        self.kitty.dispatch_keys([FOCUSED, LEADER, KeyPress.typing("z")])

        self.assertEqual(len(self.leaves()), 1)
        self.assertEqual(list((self.kitty.config_dir / RUNTIME_DIR).iterdir()), [])


class PopupFitTest(PopupTestCase):
    """The Which-key popup fitting the tab area. The font size sets how many cells the tab area holds: the compositor
    tiles the private kitty's OS window and ignores a resize it asks for, and a font size change lays the tab out
    again through the same kitty call (`TabManager.resize`) as an OS window resize."""

    def test_the_root_level_packs_into_columns_in_the_order_of_its_sections(self) -> None:
        (pane,) = self.kitty.window_ids()
        _, widest, _ = self.root_widths()
        area = self.font_where(
            pane, SMALLER_FONTS, lambda area: area.columns - FRAME_COLUMNS >= 2 * widest + len(GUTTER)
        )

        popup = self.open_popup()
        screen = self.boxed(popup)

        self.assertTrue(any(GUTTER in line for line in screen[1:-1]), f"one column: {screen}")
        # Read column by column, the cells shown are the level's in order: each section's header, then its rows, plain
        # rows before group rows; a column cut short ends in `…`.
        level = [
            cell
            for section in self.root_sections()
            for cell in (
                *(() if section.header is None else (section.header,)),
                *(f"+{row.key}" if row.group else row.key for row in sorted(section.rows, key=lambda row: row.group)),
            )
        ]
        shown = iter(level)
        cells = [cell for cell in column_major([line[2:-2] for line in screen[1:-1]]) if cell != "…"]
        self.assertTrue(all(cell in shown for cell in cells), f"{cells} out of the level's order {level}")
        self.assertLess(cell_width(screen[0]), area.columns, "the box is sized to the level, not to the tab area")
        self.assertAtTheBottomRightOfTheTabArea(popup, pane)

    def test_on_a_narrow_window_descriptions_are_cut_and_no_row_wraps(self) -> None:
        (pane,) = self.kitty.window_ids()
        key, _, first = self.root_widths()
        # Room for the separator and 4 cells of description, but not for the row shown first: its description is cut
        # in a box of any height.
        area = self.font_where(
            pane,
            LARGER_FONTS,
            lambda area: key + cell_width(SEPARATOR) + 4 <= area.columns - FRAME_COLUMNS < first,
        )

        popup = self.open_popup()
        screen = self.boxed(popup)

        columns, lines = self.kitty.size(popup)
        self.assertLessEqual(columns, area.columns)
        self.assertEqual(len(screen), lines, "a wrapped row would push the box off its window")
        self.assertTrue(all(cell_width(line) == columns for line in screen), screen)
        rows = [line for line in screen[1:-1] if SEPARATOR in line]
        self.assertTrue(any(line.endswith("… │") for line in rows), f"no description cut: {screen}")
        self.assertAtTheBottomRightOfTheTabArea(popup, pane)

    def shown_with_probe(self, popup: int, pane: int) -> tuple[list[str], Probe]:
        """The popup's whole box, and a probe over `pane` that saw the popup at the size the box shows: when the
        compositor re-tiles kitty between the two reads, both are read again."""
        for _ in range(SCREEN_READS):
            screen = self.boxed(popup)
            probe = self.probe(popup, pane)
            overlay = probe["overlay"]
            if overlay is not None and overlay["screen"] == [cell_width(screen[0]), len(screen)]:
                return screen, probe
        self.fail(f"the compositor re-tiled kitty between each of {SCREEN_READS} screen reads and probes")

    def assertFitted(self, popup: int, pane: int, asked: BoxSize, screens: dict[BoxSize, list[str]]) -> BoxSize:
        """The popup over `pane`, which asked for the box `asked`, shows a whole box of `asked` cut to the largest box
        the float host offers, at the bottom right of the tab area, all as one probe saw them, and the same box as
        when it last showed at that size (`screens`, from size to screen); the largest box."""
        screen, probe = self.shown_with_probe(popup, pane)
        overlay = probe["overlay"]
        assert overlay is not None and overlay["box"] is not None, f"no box: {probe}"
        largest = largest_box_of(probe)
        size = asked.clamped(largest)
        self.assertEqual(BoxSize(*overlay["screen"]), size, f"{asked} cut to {largest}")
        self.assertEqual(overlay["box"], bottom_right_box(probe, size))
        self.assertTrue(probe["pane_visible"], "the pane under the popup still shows")
        self.assertEqual(screen, screens.setdefault(size, screen), f"at {size} again, the box is drawn as it was")
        return largest

    def test_resizing_with_the_popup_showing_keeps_the_box_anchored_redrawn_to_fit_and_nothing_left_over(self) -> None:
        (pane,) = self.kitty.window_ids()
        self.font("0")
        popup = self.open_popup()
        asked = poll(lambda: self.asked_box(popup), POPUP_S)
        assert asked is not None, "the popup asked for no box"
        screens: dict[BoxSize, list[str]] = {}
        self.assertFitted(popup, pane, asked, screens)
        for font in LARGER_FONTS:
            self.font(font)
            # Every line of the window is the box, redrawn to fit: nothing of the box before is left.
            if self.assertFitted(popup, pane, asked, screens).columns < asked.columns:
                break
        else:
            raise RuntimeError(f"no font size in {LARGER_FONTS} narrows the tab area below the box asked for")
        self.font("0")
        self.assertFitted(popup, pane, asked, screens)
        self.close(popup)
        self.assertLogClean(self.kitty)


GO_TO_TAB_ROWS: Final = '[entry for entry in SPEC if entry.get("section") == GOTO_TAB]'
"""The Chord spec's root "Go to tab" rows, the real ones, alone."""
GO_TO_WORKSPACE_ROWS: Final = (
    '[{**entry, "children": [child for child in entry["children"] if child.get("section") == GOTO_WORKSPACE]}'
    ' for entry in SPEC if entry.get("key") == "g"]'
)
"""The Chord spec's real `g` prefix alone, its children cut to its real `g 1`..`g 9` "Go to Workspace" rows."""


class NumberedRowsTest(LiveLeaderChordTestCase):
    """The popup's numbered rows following the private kitty's tabs and Workspaces under the user's `tab_bar_filter`.

    Each test cuts its Chord spec copy down to the numbered rows it looks at, so the popup's box shows them all; the
    Workspace rows stay under the real `g` prefix, whose level shows on the turn after `g`.
    """

    which_key = WHICH_KEY_BUILD

    def more_conf(self) -> tuple[str, ...]:
        return (copy_conf_line("tab_bar_filter", self.scratch),)

    def tab(self, *workspace: str) -> int:
        """A new tab, focused, created in `workspace` when one is named, else in none; its window's id."""
        before = self.kitty.window_ids()
        self.kitty.action("launch", "--type=tab", *(f"--add-to-session={name}" for name in workspace))
        window = self.kitty.opened_since(before)
        assert window is not None, "the tab never opened"
        return window

    def three_visible_tabs(self) -> tuple[int, int, int]:
        """The private kitty's tab, two more of no Workspace and one of a Workspace, which `tab_bar_filter` hides on
        the first tab, focused: the windows of the three tabs the tab bar shows."""
        (first,) = self.kitty.window_ids()
        second, third = self.tab(), self.tab()
        _ = self.tab("alpha")
        self.focus(first)
        return first, second, third

    def test_with_three_visible_tabs_the_popup_lists_go_to_tab_rows_for_those_three_and_no_more(self) -> None:
        self.keep_only(GO_TO_TAB_ROWS)
        _ = self.three_visible_tabs()

        popup, _ = self.popup_after([HELD, FOCUSED, LEADER], "last tab")

        screen = self.kitty.screen_text(popup)
        for shown in ("tab 1", "tab 2", "tab 3"):
            self.assertIn(shown, screen)
        self.assertNotIn("tab 4", screen, "a fourth tab is open but hidden from the tab bar")
        self.assertLogClean(self.kitty)

    def test_with_two_open_workspaces_the_popup_lists_go_to_workspace_rows_for_those_two(self) -> None:
        self.keep_only(GO_TO_WORKSPACE_ROWS)
        _ = self.tab("alpha"), self.tab("beta")

        popup, _ = self.popup_after([HELD, FOCUSED, LEADER, KeyPress.typing("g")], "workspace 2")

        screen = self.kitty.screen_text(popup)
        self.assertIn("╭─ which-key g ", screen, "the popup shows the `g` level")
        self.assertIn("workspace 1", screen)
        self.assertNotIn("workspace 3", screen)
        self.assertLogClean(self.kitty)

    def test_a_tab_opened_just_before_the_press_is_listed(self) -> None:
        self.keep_only(GO_TO_TAB_ROWS)
        _ = self.tab()
        popup, _ = self.popup_after([HELD, FOCUSED, LEADER], "last tab")
        self.assertNotIn("tab 3", self.kitty.screen_text(popup))
        self.close(popup)

        _ = self.tab()
        popup, _ = self.popup_after([HELD, FOCUSED, LEADER], "tab 3")

        self.assertNotIn("tab 4", self.kitty.screen_text(popup))
        self.assertLogClean(self.kitty)

    def test_the_key_of_a_go_to_tab_row_the_popup_leaves_out_still_runs_its_chord(self) -> None:
        self.keep_only(GO_TO_TAB_ROWS)
        _, _, third = self.three_visible_tabs()
        _ = self.popup_after([HELD, FOCUSED, LEADER], "last tab")

        self.kitty.dispatch_keys([KeyPress.typing("5")])

        # kitty's goto_tab takes a number past the tabs the tab bar shows to the last of them.
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == third), self.kitty.ls())
        self.assertLogClean(self.kitty)


PROBE_KITTEN: Final = """\
import json

from kitty.fast_data_types import GLFW_PRESS, GLFW_RELEASE, add_timer, inject_key


def main(args):
    pass


def write(ran):
    with open({log!r} + ".new", "w") as log:
        json.dump(ran, log)
    __import__("os").replace({log!r} + ".new", {log!r})


def press(character, os_window_id):
    inject_key(ord(character), 0, 0, 0, GLFW_PRESS, character, os_window_id)
    inject_key(ord(character), 0, 0, 0, GLFW_RELEASE, None, os_window_id)


def now(boss, target_window_id):
    target = boss.window_id_map.get(target_window_id)
    tab = None if target is None else target.tabref()
    active = boss.active_window
    return {{
        "target": target_window_id,
        "active": None if active is None else active.id,
        "windows": sorted(boss.window_id_map),
        "floating": None if tab is None else {float_mark!r} in vars(tab),
        "stack": len(boss.mappings.keyboard_mode_stack),
        "typed": [],
    }}


def handle_result(args, answer, target_window_id, boss):
    if args[1:] == ["next_turn"]:
        add_timer(lambda _timer_id: write(now(boss, target_window_id)), 0, False)
        return
    ran = now(boss, target_window_id)
    if args[1:] != ["type"]:
        write(ran)
        return
    target = boss.window_id_map.get(target_window_id)
    ran["typed"].append(sorted(boss.window_id_map))
    press("a", target.os_window_id)

    def next_turn(_timer_id):
        ran["typed"].append(sorted(boss.window_id_map))
        press("b", target.os_window_id)
        write(ran)

    add_timer(next_turn, 0, False)


handle_result.no_ui = True
"""
"""A kitten, run as a leaf, a kitty shortcut or a Picker's row, that logs as it runs: the window kitty ran it
against, kitty's active window, every window, whether the Target window's tab floats an overlay (the float host's
mark) and how many modes are on kitty's stack. Given `type`, it then types `a` through kitty's key dispatch in its own
call and `b` on the next turn of kitty's main loop (NEXT_TURN), logging every window as each is typed (`typed`).
Given `next_turn`, it logs on the next turn of kitty's main loop instead, from a 0 s timer of kitty's armed as it
runs: run in the press's own turn, after the wait's timer the press armed, so just after the wait's end opened the
popup in the same pass over kitty's due timers (glfw/backend_utils.c dispatchTimers, kitty 0.51.1)."""
PROBE_TYPING: Final = "type"
"""The probe kitten's argument that has it type `a`, then `b` on the next turn."""
PROBE_NEXT_TURN: Final = "next_turn"
"""The probe kitten's argument that has it log on the next turn of kitty's main loop."""


class AfterCloseTestCase(LiveLeaderChordTestCase):
    """A leaf or a kitty shortcut pressed with the Which-key popup showing, the popup's binary this checkout's release
    build: the chord ends, the popup hands the Target window back, and the action runs against it in the key's own
    call; kitty removes the popup later. The private kitty has the live config's layouts, so a second pane opens on
    the right, and the probe kitten (PROBE_KITTEN) in its scratch directory, which also reads kitty on the turn after
    the press (PopupOnTheTurnAfterThePressTest)."""

    which_key = WHICH_KEY_BUILD

    def setUp(self) -> None:
        super().setUp()
        self.probe_log = self.scratch / "probe.json"
        self.probe().write_text(PROBE_KITTEN.format(log=str(self.probe_log), float_mark=FLOAT_MARK))

    def probe(self) -> Path:
        """The probe kitten (PROBE_KITTEN), written once kitty has started: kitty reads a kitten as it runs it."""
        return self.scratch / "probe.py"

    def more_conf(self) -> tuple[str, ...]:
        return (copy_conf_line("enabled_layouts", self.scratch),)

    def ran(self) -> dict[str, object]:
        """What the probe kitten logged as it ran, once it has."""
        self.assertTrue(wait_until(self.probe_log.exists), "the probe never ran")
        return cast("dict[str, object]", json.loads(self.probe_log.read_text()))

    def assertRunsAtOnce(self, key: KeyPress) -> None:
        """`key`, typed with the popup showing over the left of two panes, runs the probe kitten in its own call,
        before kitty removed the popup's overlay: against the Target window, kitty's active window, the tab floating
        nothing and no mode on kitty's stack; nothing started, the popup gone afterwards, the Target window's screen
        and hooks as before the popup, kitty's log clean. The binary asks the float host for nothing but its box."""
        left, _right = self.two_panes()
        screen = screen_at_rest(self.kitty, left)
        hooks = window_hooks(self.kitty, left)
        popup = self.open_popup()
        window = self.kitty.window(popup)
        assert window is not None
        self.assertEqual(set(window["user_vars"]), {BOX_VAR}, "the binary asks the float host only for its box")

        started = self.kitty.dispatch_keys([key])

        ran = self.ran()
        self.assertEqual(ran["target"], left)
        self.assertEqual(ran["active"], left, "the popup's overlay was kitty's active window as it ran")
        self.assertIn(popup, cast("list[int]", ran["windows"]), "it ran only once kitty had removed the popup")
        self.assertIs(ran["floating"], False, "the tab still floated the popup as it ran")
        self.assertEqual(ran["stack"], 0)
        self.assertEqual(started, frozenset())
        self.assertPopupGone(popup)
        self.assertEqual(screen_at_rest(self.kitty, left), screen)
        self.assertEqual(window_hooks(self.kitty, left), hooks)
        self.assertLogClean(self.kitty)

    def assertMovesToThePaneOnTheRight(self, key: KeyPress) -> None:
        """`key`, typed with the popup showing over the left of two panes, the Target window, moves focus to the pane
        on its right, the key recorder, in its own call: a key typed in that turn and one on the next turn, both
        before kitty removed the popup, reach the recorder's program."""
        target, recorder, received = self.target_beside_recorder()
        popup = self.open_popup()

        self.assertKeysTypedInItsTurnAndTheNextReach([key], popup, received)

        self.assertEqual(self.kitty.active_window(), recorder)
        self.assertNotEqual(recorder, target)
        self.assertPopupGone(popup)
        self.assertLogClean(self.kitty)

    def assertKeysReachTheTargetWindow(self, key: KeyPress) -> None:
        """`key`, typed with the popup showing over the key recorder, the Target window: a key typed in that turn and
        one on the next turn, both before kitty removed the popup, reach the recorder's program; none is lost to the
        dying popup."""
        _target, received = self.recorder_pane()
        popup = self.open_popup()

        self.assertKeysTypedInItsTurnAndTheNextReach([key], popup, received)

        self.assertPopupGone(popup)
        self.assertLogClean(self.kitty)


class PopupOnTheTurnAfterThePressTest(AfterCloseTestCase):
    """The Which-key popup opening on kitty's main-loop turn after the press, as kitty sees it in that turn."""

    def test_the_popup_shows_on_the_turn_after_the_press_at_the_root_level_over_the_target_window(self) -> None:
        left, _right = self.two_panes()
        windows = self.kitty.window_ids()

        handled = self.kitty.handle_keys([HELD, FOCUSED, LEADER, Action(f"kitten {self.probe()} {PROBE_NEXT_TURN}")])

        self.assertEqual(handled.started, frozenset(), "a process started in the press's own turn")
        ran = self.ran()
        (popup,) = set(cast("list[int]", ran["windows"])) - windows
        self.assertEqual(ran["target"], left, "the Target window")
        self.assertEqual(ran["active"], popup, "the popup's overlay is kitty's active window")
        self.assertIs(ran["floating"], True, "the Target window's tab floats the popup")
        self.assertEqual(ran["stack"], 1, "the chord's mode")
        self.assertTrue(poll(lambda: shows(self.kitty, popup, "╭─ which-key ─"), POPUP_S), "not the root level")
        _ = self.assertFloatsOver(popup, left, "the popup")
        self.close(popup)
        self.assertLogClean(self.kitty)


class LeafAfterCloseTest(AfterCloseTestCase):
    """A leaf pressed with the Which-key popup showing: the chord ends, the popup hands the Target window back, and the
    leaf runs against it in the key's own call. Esc hands it back the same way, with nothing run."""

    def setUp(self) -> None:
        super().setUp()
        chords = {"n": "neighboring_window right", "w": f"kitten {self.probe()}"}
        with_chords(self.spec, chords)  # read on the next press, as any Chord spec edit is

    def test_a_leaf_runs_in_its_keys_call_against_the_target_window_kittys_active_window_the_tab_floating_nothing(
        self,
    ) -> None:
        self.assertRunsAtOnce(KeyPress.typing("w"))

    def test_neighboring_window_with_the_popup_showing_moves_from_the_target_window_to_the_pane_on_its_right(
        self,
    ) -> None:
        self.assertMovesToThePaneOnTheRight(KeyPress.typing("n"))

    def test_a_key_typed_in_the_leafs_own_turn_and_one_on_the_next_turn_reach_the_target_windows_program(
        self,
    ) -> None:
        self.assertKeysReachTheTargetWindow(KeyPress.typing("w"))

    def test_keys_typed_after_esc_reach_the_target_windows_program(self) -> None:
        self.assertKeysReachTheTargetWindow(ESCAPE)

    def test_a_leader_key_typed_in_the_leafs_own_turn_starts_a_chord_over_the_target_window(self) -> None:
        (target,) = self.kitty.window_ids()
        popup = self.open_popup()

        # From a 0 s timer of kitty's, as a keyboard key: a key the key kitten hands on from its own call carries the
        # window active as it started (Boss.combine falls back to window_for_dispatch, boss.py:2173), here the popup's.
        handled = self.kitty.handle_keys([NEXT_TURN, KeyPress.typing("z"), LEADER, KeyPress.typing("y")])

        self.assertIn(popup, handled.windows[1], "kitty removed the popup before the Leader key in the leaf's own turn")
        self.assertEqual(settled(self.leaves, QUIET_S), [("z", target), ("y", target)])
        self.assertPopupGone(popup)
        self.assertLogClean(self.kitty)

    def test_an_alias_with_the_popup_showing_runs_expanded_against_the_target_window(self) -> None:
        (target,) = self.kitty.window_ids()
        popup = self.open_popup()

        self.kitty.dispatch_keys([KeyPress.typing("e")])

        self.assertTrue(wait_until(lambda: self.leaves() == [("alias", target)]), self.leaves())
        self.assertPopupGone(popup)
        self.assertLogClean(self.kitty)

    def test_a_leaf_kitty_runs_nothing_for_with_the_popup_showing_shows_in_kittys_error_window(self) -> None:
        _ = self.open_popup()

        shown = self.error_window_after(KeyPress.typing("q"))

        self.assertIn("kitty ran nothing for `bogus_action`", shown)

    def test_a_leaf_that_raises_with_the_popup_showing_shows_its_error_in_kittys_error_window(self) -> None:
        _ = self.open_popup()

        shown = self.error_window_after(KeyPress.typing("i"))

        self.assertIn(BROKEN_ERROR, shown)

    def test_a_leaf_runs_before_a_close_of_the_target_window_in_its_own_turn(self) -> None:
        left, right = self.two_panes()
        popup = self.open_popup()

        self.kitty.dispatch_keys([KeyPress.typing("z"), Action("close_window", left)])

        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {right}), self.kitty.window_ids())
        self.assertEqual(self.leaves(), [("z", left)])
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), {right}, "kitty's error window opened")
        self.assertPopupGone(popup)
        self.assertLogClean(self.kitty)

    def test_once_kitty_removed_the_target_window_no_leaf_comes_its_close_ended_the_chord(self) -> None:
        # The launcher never finds the Target window gone: kitty takes it out of its window map and calls its close
        # watchers, the chord's hook among them, in one call (Boss.on_child_death).
        left, right = self.two_panes()
        popup = self.open_popup()

        self.kitty.dispatch_keys([Action("close_window", left)])
        self.assertTrue(wait_until(lambda: left not in self.kitty.window_ids()), self.kitty.window_ids())
        self.kitty.dispatch_keys([FocusChange("pane", right), KeyPress.typing("z")])

        self.assertPopupGone(popup)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), {right}, "kitty's error window opened")
        self.assertEqual(self.leaves(), [])
        self.assertLogClean(self.kitty)

    def test_g_o_with_the_popup_showing_opens_the_workspace_picker_over_the_target_window_on_a_clean_stack(
        self,
    ) -> None:
        self.skip_without_the_pickers_binary()
        with_chord_action(self.spec, ("g", "o"), f"kitten {self.scratch}/scripts/picker_kitten.py workspaces")
        (target,) = self.kitty.window_ids()
        popup, _handled = self.popup_after([HELD, FOCUSED, LEADER, KeyPress.typing("g")], "╭─ which-key g ")
        before = self.kitty.window_ids()

        # The probe runs against kitty's active window in o's own turn, before kitty can remove the popup.
        self.kitty.dispatch_keys([KeyPress.typing("o"), Action(f"kitten {self.probe()}")])

        picker = self.kitty.opened_since(before, timeout_s=POPUP_S)
        assert picker is not None, f"the {WORKSPACE_PICKER} never opened; kitty's log:\n{self.kitty.log.read_text()}"
        ran = self.ran()
        self.assertEqual(ran["windows"], sorted((target, popup, picker)), "it opened once kitty removed the popup")
        self.assertEqual(ran["active"], picker)
        self.assertIs(ran["floating"], True, "the Picker floats, its float mark in the popup's place")
        self.assertEqual(ran["stack"], 0)
        self.assertIsNotNone(poll(lambda: shows(self.kitty, picker, WORKSPACE_PICKER)), self.kitty.screen_text(picker))
        self.assertPopupGone(popup)
        self.assertEqual(self.kitty.window_ids(), {target, picker})
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {target}), self.kitty.window_ids())
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])  # no mode was left on kitty's stack
        self.assertEqual(self.leaves(), [("z", target)])
        self.assertLogClean(self.kitty)


class PickerGivesWayToThePopupTest(AfterCloseTestCase):
    """A Leader chord pressed in the Command palette, which hands its Target window back at the press: the popup opens
    over the Target window on the turn after the press, whether kitty has removed the palette by then or not, a leaf
    typed with the popup showing runs against the Target window, and the palette's own chord pressed with the popup
    showing opens nothing (pressed_again)."""

    def setUp(self) -> None:
        self.skip_without_the_pickers_binary()
        super().setUp()
        # The checkout's Pickers' kitten, as open_picker runs it.
        chords = {"w": f"kitten {self.probe()}", "p": f"kitten {PICKER_KITTEN} commands"}
        with_chords(self.spec, chords)  # read on the next press, as any Chord spec edit is

    def test_a_leader_chord_pressed_in_the_palette_shows_the_popup_over_the_target_window(self) -> None:
        target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids() - {palette}

        # The probe runs in the press's own turn, before kitty can remove the palette: idle, kitty removes it before
        # even a 0 s wait ends, so only this sees the Target window handed back with the palette still there.
        popup, _handled = self.popup_after([HELD, FOCUSED, LEADER, Action(f"kitten {self.probe()}")], "╭─ which-key ")

        at_the_press = self.ran()
        self.assertIn(palette, cast("list[int]", at_the_press["windows"]), "kitty removed the palette in the press")
        self.assertEqual(at_the_press["active"], target, "the palette was still kitty's active window")
        self.assertIs(at_the_press["floating"], False, "the tab still floated the palette")
        self.assertEqual(at_the_press["stack"], 1, "the chord's mode")
        self.probe_log.unlink()
        probe = self.assertFloatsOver(popup, target, "the popup")
        overlay = probe["overlay"]
        assert overlay is not None and overlay["box"] is not None, f"no box: {probe}"
        self.assertPaletteRemoved(palette)
        self.kitty.dispatch_keys([KeyPress.typing("w")])
        ran = self.ran()
        self.assertEqual((ran["target"], ran["active"]), (target, target))
        self.assertPopupGone(popup)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)
        # x is a root chord key (close_tab): w did not reach the program, and x does only with the mode off.
        self.kitty.dispatch_keys([KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x", "the leaf left a mode on kitty's stack")
        self.assertLogClean(self.kitty)

    def test_the_palettes_chord_with_the_popup_showing_opens_nothing_and_the_next_key_reaches_the_program(
        self,
    ) -> None:
        _target, received, palette = self.palette_over_recorder()
        windows = self.kitty.window_ids() - {palette}
        popup = self.open_popup()
        self.assertPaletteRemoved(palette)

        started = self.kitty.dispatch_keys([KeyPress.typing("p")])

        self.assertEqual(started, frozenset(), "a second palette started its process")
        self.assertPopupGone(popup)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)
        self.assertEqual(
            settled(received.read_bytes, QUIET_S), b"", "p reached the program underneath: the chord had already ended"
        )
        self.kitty.dispatch_keys([KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x", "the leaf left a mode on kitty's stack")
        self.assertLogClean(self.kitty)


F7: Final = KeyPress(FUNCTIONAL_KEYS["f7"])
F8: Final = KeyPress(FUNCTIONAL_KEYS["f8"])
F9: Final = KeyPress(FUNCTIONAL_KEYS["f9"])
ALT_L: Final = KeyPress(ord("l"), mods=ALT)
"""kitty.conf's pane-navigation shortcut to the window on the right."""
ALT_BACKSLASH: Final = KeyPress(ord("\\"), ord("|"), ALT)
"""kitty.conf's new-split shortcut: a pane beside the active one."""


class ShortcutAfterCloseTest(AfterCloseTestCase):
    """A kitty shortcut pressed with the Which-key popup showing: the chord ends, the popup hands the Target window
    back, and the shortcut runs against it in the key's own call. The private kitty also has the live config's
    new-split, pane-navigation and Command palette shortcuts, the probe kitten on F9, a kitty shortcut on `z` (a root
    leaf's key of the test chords), and two shortcuts limited by `--when-focus-on`: F8 to the key recorder (the Target
    window's program), F7 to the popup's binary. The probe and pane-navigation tests tell running at once from running
    once kitty removed the popup; the split and Picker's-key tests show each shortcut's own effect relative to the
    Target window."""

    def more_conf(self) -> tuple[str, ...]:
        options = ("map alt+\\", "map alt+l", "map ctrl+shift+;")
        return (
            *super().more_conf(),
            *(copy_conf_line(option, self.scratch) for option in options),
            f"map f9 kitten {self.probe()}",
            SHORTCUT_ON_Z,
            f"map --when-focus-on cmdline:{RECORDER.name} f8 kitten {self.leaf} f8",
            f"map --when-focus-on cmdline:{WHICH_KEY_BUILD.name} f7 kitten {self.leaf} f7",
        )

    def test_a_shortcut_runs_in_its_keys_call_against_the_target_window_kittys_active_window_the_tab_floating_nothing(
        self,
    ) -> None:
        self.assertRunsAtOnce(F9)

    def test_a_new_split_with_the_popup_showing_opens_beside_the_target_window(self) -> None:
        left, right = self.two_panes()
        popup = self.open_popup()
        before = self.kitty.window_ids()

        self.kitty.dispatch_keys([ALT_BACKSLASH])

        split = self.kitty.opened_since(before, timeout_s=POPUP_S)
        assert split is not None, f"no split opened; kitty's log:\n{self.kitty.log.read_text()}"
        self.assertPopupGone(popup)
        self.assertEqual(self.kitty.window_ids(), {left, right, split})
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == split), self.kitty.ls())
        # Split off the Target window: it and the split share the half the other pane does not. Compared with each
        # other only, since OS window sizes vary while other private kitties re-tile the screen.
        left_columns, split_columns, right_columns = settled(
            lambda: tuple(self.kitty.size(window)[0] for window in (left, split, right)), QUIET_S
        )
        self.assertGreater(right_columns, max(left_columns, split_columns))
        self.assertLogClean(self.kitty)

    def test_pane_navigation_with_the_popup_showing_moves_from_the_target_window_to_the_pane_on_its_right(
        self,
    ) -> None:
        self.assertMovesToThePaneOnTheRight(ALT_L)

    def test_a_pickers_key_with_the_popup_showing_closes_the_popup_and_opens_the_picker_over_the_target_window(
        self,
    ) -> None:
        self.skip_without_the_pickers_binary()
        target, other = self.two_panes()
        popup = self.open_popup()
        before = self.kitty.window_ids()

        self.kitty.dispatch_keys([CTRL_SHIFT_SEMICOLON])

        palette = self.kitty.opened_since(before, timeout_s=POPUP_S)
        assert palette is not None, f"the {COMMAND_PALETTE} never opened; kitty's log:\n{self.kitty.log.read_text()}"
        self.assertPopupGone(popup)
        self.assertEqual(self.kitty.window_ids(), {target, other, palette})
        self.assertPaletteClosesItsTargetWindow(palette, other)
        self.assertLogClean(self.kitty)

    def test_a_chord_key_that_is_also_a_kitty_shortcut_acts_as_the_chord_key_with_the_popup_showing(self) -> None:
        (target,) = self.kitty.window_ids()
        popup = self.open_popup()

        self.kitty.dispatch_keys([KeyPress.typing("z")])

        self.assertTrue(wait_until(lambda: self.leaves() == [("z", target)]), self.leaves())
        self.assertPopupGone(popup)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), {target}, "the kitty shortcut on z opened a tab")
        self.assertLogClean(self.kitty)

    def test_a_shortcut_limited_to_the_target_windows_program_does_nothing_with_the_popup_showing(self) -> None:
        # kitty judges --when-focus-on against its active window, the popup's overlay (kitty/keys.py:174), and hands
        # the key to the overlay when no definition applies: the chord stays pending (the PRD's accepted edge).
        target, received = self.recorder_pane()
        popup = self.open_popup()

        self.kitty.dispatch_keys([F8])

        self.assertEqual(settled(self.leaves, QUIET_S), [])
        self.assertIn(popup, self.kitty.window_ids(), "the popup closed")
        self.kitty.dispatch_keys([KeyPress.typing("z")])
        self.assertTrue(wait_until(lambda: self.leaves() == [("z", target)]), self.leaves())
        self.assertPopupGone(popup)
        self.assertEqual(received.read_bytes(), b"", "the Target window's program received a key")
        self.assertLogClean(self.kitty)

    def test_a_shortcut_limited_to_the_popups_binary_fires_against_the_target_window(self) -> None:
        target, received = self.recorder_pane()
        popup = self.open_popup()

        self.kitty.dispatch_keys([F7])

        self.assertTrue(wait_until(lambda: self.leaves() == [("f7", target)]), self.leaves())
        self.assertPopupGone(popup)
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"")
        self.assertLogClean(self.kitty)


class PickerResultTest(AfterCloseTestCase):
    """A Picker's result (a Command run from the Command palette), the Pickers' binary installed: the palette hands its
    Target window back and the Command runs against it in the reply's own call. The private kitty maps the probe
    kitten, typing (PROBE_TYPING), on F10, so the palette lists it as a Command."""

    def setUp(self) -> None:
        self.skip_without_the_pickers_binary()
        super().setUp()

    def more_conf(self) -> tuple[str, ...]:
        return (*super().more_conf(), f"map f10 kitten {self.probe()} {PROBE_TYPING}")

    def palette_on_the_probe(self) -> int:
        """The Command palette over kitty's active window, the probe's Command (F10's) selected: its window."""
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, f"probe.py {PROBE_TYPING}")
        selected = poll(lambda: shows(self.kitty, palette, f"{MARKER} kitten"))
        self.assertIsNotNone(selected, self.kitty.screen_text(palette))
        return palette

    def test_a_command_runs_in_the_replys_call_against_the_target_window_and_the_keys_typed_next_reach_it(
        self,
    ) -> None:
        target, received = self.recorder_pane()
        palette = self.palette_on_the_probe()

        self.kitty.press("enter", palette)

        ran = self.ran()
        self.assertEqual(ran["target"], target)
        self.assertEqual(ran["active"], target, "the palette's overlay was kitty's active window as it ran")
        self.assertIn(palette, cast("list[int]", ran["windows"]), "it ran only once kitty had removed the palette")
        self.assertIs(ran["floating"], False, "the tab still floated the palette as it ran")
        typed = cast("list[list[int]]", ran["typed"])
        self.assertEqual([palette in windows for windows in typed], [True, True], "typed once the palette was gone")
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"ab")
        self.assertPaletteRemoved(palette)
        self.assertLogClean(self.kitty)

    def test_a_target_window_closed_while_the_palette_was_open_is_named_in_kittys_error_window_and_nothing_runs(
        self,
    ) -> None:
        left, right = self.two_panes()
        palette = self.palette_on_the_probe()

        # kitty leaves an overlay open when the window under it closes.
        self.kitty.dispatch_keys([Action("close_window", left)])
        self.assertTrue(wait_until(lambda: left not in self.kitty.window_ids()), self.kitty.window_ids())
        self.assertEqual(self.kitty.window_ids(), {right, palette})
        before = self.kitty.window_ids()
        self.kitty.press("enter", palette)

        _, shown = error_window(self.kitty, before)
        self.assertIn(f"The Target window (id {left}) closed before the row could run.", shown)
        self.assertFalse(self.probe_log.exists(), "the Command ran")
        self.assertPaletteRemoved(palette)
        self.assertLogClean(self.kitty)


class PopupFocusLossTest(TracedChordTestCase):
    """The Which-key popup showing, its binary this checkout's release build: the popup's overlay losing focus ends
    the chord at once and the popup closes, so a chord key `z` handed in the same turn as the focus change runs no
    leaf, where a chord still pending would run it. No real pointer is moved: a click is the focus call kitty makes for
    a press in a window that is not its active one (Boss.switch_focus_to_in_active_tab, kitty/mouse.c:949). The Target
    window closing as the popup opens ends the chord the same way, with no error window; the chord's trace line shows
    that the popup opened before the close ended the chord."""

    which_key = WHICH_KEY_BUILD

    def test_a_click_on_another_pane_with_the_popup_showing_ends_the_chord_and_the_next_key_reaches_that_pane(
        self,
    ) -> None:
        _target, recorder, received = self.target_beside_recorder()
        windows = self.kitty.window_ids()
        popup = self.open_popup()

        self.kitty.dispatch_keys([FocusChange("pane", recorder), KeyPress.typing("z")])

        self.assertPopupGone(popup)
        self.assertEndedAndKeyReached(received, windows)

    def test_a_click_on_the_box_ends_the_chord_and_the_next_key_reaches_the_target_windows_program(self) -> None:
        target, received = self.recorder_pane()
        windows = self.kitty.window_ids()
        popup = self.open_popup()

        # kitty's hit test takes the first window holding the pointer in creation order (kitty/mouse.c:1152-1158):
        # the pane under the box, still visible in the layout, so a press on the box hands that pane focus.
        self.kitty.dispatch_keys([FocusChange("pane", target), KeyPress.typing("z")])

        self.assertPopupGone(popup)
        self.assertEndedAndKeyReached(received, windows)

    def test_another_app_taking_focus_with_the_popup_showing_ends_the_chord(self) -> None:
        _target, received = self.recorder_pane()
        windows = self.kitty.window_ids()
        popup = self.open_popup()

        # kitty, told another app took focus, reads z as no chord key: the overlay, still kitty's active window, gets
        # it, where the other app would have had it. Once kitty removed the overlay, x reaches the Target window's
        # program: no mode is left on kitty's stack (x is a root chord key).
        self.kitty.dispatch_keys([FocusChange("os_window", 0), KeyPress.typing("z"), FOCUSED])
        self.assertPopupGone(popup)
        self.kitty.dispatch_keys([FOCUSED, KeyPress.typing("x")])

        self.assertEndedAndKeyReached(received, windows, b"x")

    def test_the_target_window_closing_as_the_popup_opens_ends_the_chord_closes_the_popup_and_opens_no_error_window(
        self,
    ) -> None:
        target, recorder, received = self.target_beside_recorder()

        # Held: no other app taking focus ends the chord, only the close can. kitty only marks the Target window for
        # close in the press's turn and removes it on a later one, so the popup opens on the turn after the press over
        # the window kitty is closing; kitty removing it ends the chord and the popup closes. z goes in once both are
        # gone: a chord left pending would take it, an error window would take focus from the recorder.
        self.kitty.dispatch_keys([HELD, FOCUSED, LEADER, Action("close_window", target)])
        self.assertTrue(wait_until(lambda: target not in self.kitty.window_ids()), "kitty never removed the window")
        self.assertTrue(wait_until(lambda: running(WHICH_KEY_BUILD) == [], POPUP_S), "kitty-which-key still runs")
        (line,) = self.trace(1)
        stamps = line.get("popup")
        assert isinstance(stamps, JsonObject), f"the popup was never asked for: {line}"
        self.assertIn("opened_us", stamps, "the popup never opened over the closing Target window")
        self.assertEqual(line["end"], "cancelled", line)
        self.assertLess(
            number(stamps, "opened_us"), number(line, "end_us"), "the close ended the chord before the popup opened"
        )
        self.kitty.dispatch_keys([KeyPress.typing("z")])

        self.assertEqual(
            settled(self.kitty.window_ids, QUIET_S), {recorder}, "a window stayed or an error window opened"
        )
        self.assertEndedAndKeyReached(received, {recorder})


class MissingBinaryTest(TracedChordTestCase):
    """The Which-key popup's binary not installed in the private kitty's home: the first chord still pending on the
    turn after the press ends, failed, with kitty's error window naming the binary's path and the command that
    installs it; later chords still pending then open nothing and run; a chord whose keys all come in the press's own
    turn runs; installing the binary brings the popup back."""

    def error_window_at_the_waits_end(self, *presses: Step) -> tuple[int, str]:
        """`presses`, then PAST_THE_WAIT: kitty's error window (assertErrorWindowNames), its program the only process
        started; and what it shows."""
        windows = self.kitty.window_ids()

        handled = self.kitty.handle_keys([*presses, PAST_THE_WAIT])

        error, text = self.assertErrorWindowNames(windows)
        window = self.kitty.window(error)
        assert window is not None
        self.assertEqual(handled.started, frozenset({window["pid"]}), "a process started beside the error window's")
        return error, text

    def test_the_waits_end_ends_the_chord_and_kittys_error_window_names_the_binary_and_the_install_command(
        self,
    ) -> None:
        self.assertFirstErrorEndsTheChord(self.error_window_at_the_waits_end)

    def test_after_the_first_error_a_chord_pending_at_any_level_runs_its_leaf_with_no_error_window(self) -> None:
        self.assertLaterPendingChordsRunWithNothingOpened(self.error_window_at_the_waits_end)

    def test_installing_the_binary_mid_session_opens_the_next_chords_popup(self) -> None:
        skip_unless_built(self, WHICH_KEY_BUILD)
        error, _ = self.error_window_at_the_waits_end(HELD, FOCUSED, LEADER)
        self.close_error_window(error)

        self.popup_binary_in_home.symlink_to(WHICH_KEY_BUILD)
        popup = self.open_popup()
        self.close(popup)

        self.assertEqual([line["end"] for line in self.trace(2)], ["failed", "cancelled"])
        self.assertLogClean(self.kitty)

    def test_a_chord_typed_in_the_presss_own_turn_runs_with_no_error_window(self) -> None:
        self.assertChordTypedInThePresssOwnTurnRuns()


DOCTORED: Final = VERSION + 1
"""The level message version the launcher's copy in VersionMismatchTest speaks: one this checkout's binary refuses."""


class VersionMismatchTest(TracedChordTestCase):
    """A half-upgraded install: the launcher, a copy of this checkout's code doctored to send levels of version
    DOCTORED, against this checkout's release build of the popup's binary, which refuses them."""

    which_key = WHICH_KEY_BUILD

    def copy(self, root: Path) -> Path:
        spec = launcher_copy(root)
        doctor_launcher_copy(root, "level.py", "VERSION", VERSION, DOCTORED)
        return spec

    def error_window_at_the_waits_end(self, *presses: Step) -> tuple[int, str]:
        """`presses`, then PAST_THE_WAIT: kitty's error window, once it names both versions (assertErrorWindowNames);
        and what it shows."""
        windows = self.kitty.window_ids()

        _ = self.kitty.handle_keys([*presses, PAST_THE_WAIT])

        return self.assertErrorWindowNames(windows, f"level v{DOCTORED}", f"kitty-which-key v{VERSION}")

    def test_the_waits_end_draws_nothing_ends_the_chord_and_kittys_error_window_names_both_versions_and_the_install_command(
        self,
    ) -> None:
        self.assertFirstErrorEndsTheChord(self.error_window_at_the_waits_end)

    def test_after_the_first_error_a_chord_pending_at_any_level_starts_no_binary_and_runs_its_leaf(self) -> None:
        self.assertLaterPendingChordsRunWithNothingOpened(self.error_window_at_the_waits_end)

    def test_a_chord_typed_in_the_presss_own_turn_runs_while_the_versions_differ(self) -> None:
        self.assertChordTypedInThePresssOwnTurnRuns()


PENDING_MODE: Final = "Pending mode change"
"""What kitty logs for a synchronized update ended with none open (kitty/screen.c): a box request's resize ended it."""


class LevelChangeTest(PopupTestCase):
    """With the Which-key popup showing, each key that changes the chord's level redraws the popup at once to the new
    level, in its box, with the keys pressed so far in its title; its binary this checkout's release build. Each key
    goes in on a later turn of kitty's main loop than the popup's open, and the test waits for the popup's redraw
    (that the level is sent in the key's own call is pinned by the unit test
    LevelChangeTest.test_a_prefix_sends_its_level_once_at_once_with_no_wait)."""

    def setUp(self) -> None:
        super().setUp()
        split = {"key": "x", "action": f"kitten {self.leaf} upper_split", "desc": "upper split"}
        upper = {"key": "bar", "group": "+split", "children": [split]}
        with_chord_entries(self.spec, [{"key": "shift+u", "group": "+upper", "children": [upper]}])

    def assertNoUpdateEndedEarly(self) -> None:
        log = self.kitty.log.read_text()
        self.assertNotIn(PENDING_MODE, log, f"a synchronized update ended early:\n{log}")

    def test_a_prefix_redraws_the_popup_at_once_in_a_smaller_box_and_backspace_redraws_the_root(self) -> None:
        (pane,) = self.kitty.window_ids()
        popup = self.open_popup()
        root = self.boxed(popup)
        window = self.kitty.window(popup)
        assert window is not None

        lines = self.redrawn(popup, "╭─ which-key u ", PREFIX)

        self.assertTrue(any("slash below" in line for line in lines), lines)
        prefix = self.boxed(popup)  # every line of the window is the box: nothing of the root's box is left
        self.assertEqual(prefix[0], lines[0])
        self.assertLess(len(prefix), len(root), "the prefix's level gets a smaller box")
        self.assertAtTheBottomRightOfTheTabArea(popup, pane)
        self.assertEqual(running(WHICH_KEY_BUILD), [window["pid"]], "the same popup")

        _ = self.redrawn(popup, "╭─ which-key ─", BACKSPACE)

        self.assertEqual(self.boxed(popup), root, "the root level as it showed")
        self.assertAtTheBottomRightOfTheTabArea(popup, pane)
        self.close(popup)
        self.assertNoUpdateEndedEarly()  # nor did the binary's exit end one with none open
        self.assertLogClean(self.kitty)

    def test_the_title_shows_the_keys_pressed_so_far_as_they_show(self) -> None:
        popup = self.open_popup()

        lines = self.redrawn(popup, "╭─ which-key U | ", KeyPress.typing("U"), KeyPress.typing("|"))

        self.assertTrue(any("upper split" in line for line in lines), lines)
        self.close(popup)
        self.assertNoUpdateEndedEarly()
        self.assertEqual(self.leaves(), [], "nothing ran")


EXITED: Final = "exited before the Leader chord ended"
"""What kitty's error window says when the popup's binary exited while its chord was pending."""
FAILED_CHORDS: Final = 20
"""How many chords whose popup's binary is killed run between the two counts of kitty's open fds."""
LEVEL_CHANGES: Final = 64
"""A bound on the prefix and Backspace pairs typed at a stopped binary: its pipe fills after about 17 (16 root levels
of the Chord spec as it is fit in a 64 KiB pipe, the small prefix level merging into a page)."""


def _kill(pid: int) -> None:
    """Kill process `pid`, if it still runs."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)


class PopupFailureTestCase(TracedChordTestCase):
    """The Which-key popup's binary failing after it started: the chord ends, failed, and kitty's error window says so,
    with no traceback prompt, naming the binary's path and the command that installs it; nothing is left behind and
    the next key reaches the Target window's program."""

    def assertNextKeysAsBefore(self, error: int, target: int, received: Path) -> None:
        """Once the error window `error` closed, `x` (a root chord key) reaches the Target window `target`'s program,
        whose received bytes go to `received`, so no mode is left on kitty's stack, and the next chord runs."""
        self.close_error_window(error)
        self.kitty.dispatch_keys([FOCUSED, KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])
        self.assertEqual(self.leaves(), [("z", target)])


class PopupFailureTest(PopupFailureTestCase):
    """This checkout's release build failing while the popup shows."""

    which_key = WHICH_KEY_BUILD

    def assertSignalFailsThePopupCleanly(self, signal_number: int) -> None:
        target, received = self.recorder_pane()
        hooks, screen = window_hooks(self.kitty, target), screen_at_rest(self.kitty, target)
        windows = self.kitty.window_ids()
        _ = self.open_popup()
        (binary,) = running(WHICH_KEY_BUILD)

        os.kill(binary, signal_number)  # the private kitty's own child, this checkout's build

        error, _ = self.assertErrorWindowNames(windows, EXITED)
        self.assertEqual(window_hooks(self.kitty, target), hooks, "a hook left on the Target window")
        self.assertEqual(screen_at_rest(self.kitty, target), screen, "the screen under the popup is not as it was")
        self.assertEqual([line["end"] for line in self.trace(1)], ["failed"])
        self.assertNextKeysAsBefore(error, target, received)
        self.assertLogClean(self.kitty)

    def test_killing_the_binary_ends_the_chord_and_kittys_error_window_says_it_exited(self) -> None:
        self.assertSignalFailsThePopupCleanly(signal.SIGKILL)

    def test_terminating_the_binary_ends_the_chord_and_kittys_error_window_says_it_exited(self) -> None:
        self.assertSignalFailsThePopupCleanly(signal.SIGTERM)

    def test_a_stopped_binary_whose_pipe_fills_closes_the_popup_and_kittys_error_window_names_the_full_pipe(
        self,
    ) -> None:
        target, _received = self.recorder_pane()  # keys typed after the chord ended reach the recorder
        hooks = window_hooks(self.kitty, target)
        windows = self.kitty.window_ids()
        popup = self.open_popup()
        (binary,) = running(WHICH_KEY_BUILD)
        self.addCleanup(_kill, binary)  # a stopped binary left by a failed test

        os.kill(binary, signal.SIGSTOP)
        for _ in range(LEVEL_CHANGES):  # bounded: the pipe fills long before
            self.kitty.dispatch_keys([PREFIX, BACKSPACE])
            if self.kitty.window_ids() - windows - {popup}:
                break

        error, _ = self.assertErrorWindowNames(windows, "level pipe is full")
        self.assertEqual(window_hooks(self.kitty, target), hooks, "a hook left on the Target window")
        self.assertEqual([line["end"] for line in self.trace(1)], ["failed"])
        self.close_error_window(error)
        self.assertLogClean(self.kitty)

    def test_many_failed_chords_leave_kittys_open_fds_as_they_were(self) -> None:
        target, received = self.recorder_pane()

        def killed_popup() -> None:
            windows = self.kitty.window_ids()
            _ = self.open_popup()
            (binary,) = running(WHICH_KEY_BUILD)
            os.kill(binary, signal.SIGKILL)
            error, _ = self.assertErrorWindowNames(windows, EXITED)
            self.close_error_window(error)

        killed_popup()  # kitty opens what a first popup needs once
        # Each count once it held for QUIET_S: a remote-control connection may be closing as it is taken.
        before = settled(lambda: kitty_fds(self.kitty), QUIET_S)
        for _ in range(FAILED_CHORDS):
            killed_popup()

        self.assertEqual(settled(lambda: kitty_fds(self.kitty), QUIET_S), before)
        self.assertEqual([line["end"] for line in self.trace(FAILED_CHORDS + 1)], ["failed"] * (FAILED_CHORDS + 1))
        self.kitty.dispatch_keys([FOCUSED, KeyPress.typing("x")])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("z")])
        self.assertEqual(self.leaves(), [("z", target)])
        self.assertLogClean(self.kitty)


class EarlyExitTestCase(PopupFailureTestCase):
    """A stand-in for the popup's binary in the private home, `stand_in` its script, that exits before drawing
    anything: the wait's end ends the chord as a crash does."""

    stand_in: ClassVar[str] = ""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        directory = Path(tempfile.mkdtemp(prefix="stand-in-"))
        cls.addClassCleanup(shutil.rmtree, directory)
        binary = directory / WHICH_KEY_BINARY.name
        binary.write_text(cls.stand_in)
        binary.chmod(0o755)
        cls.which_key = binary

    def assertTheWaitsEndFailsThePopup(self) -> None:
        """The wait's end ends the chord and kitty's error window says the binary exited; nothing is left behind."""
        target, received = self.recorder_pane()
        hooks = window_hooks(self.kitty, target)
        windows = self.kitty.window_ids()

        _ = self.kitty.handle_keys([HELD, FOCUSED, LEADER, PAST_THE_WAIT])

        error, _ = self.assertErrorWindowNames(windows, EXITED)
        self.assertEqual(window_hooks(self.kitty, target), hooks, "a hook left on the Target window")
        self.assertEqual([line["end"] for line in self.trace(1)], ["failed"])
        self.assertNextKeysAsBefore(error, target, received)
        self.assertLogClean(self.kitty)


class ExitAsItStartsTest(EarlyExitTestCase):
    stand_in = "#!/bin/sh\nexit 0\n"

    def test_a_binary_exiting_as_it_starts_fails_the_popup_as_a_crash_does(self) -> None:
        self.assertTheWaitsEndFailsThePopup()


class ExitOnceLaidOutTest(EarlyExitTestCase):
    stand_in = f"#!/bin/sh\ncat <&{READY_FD} >/dev/null\necho 'a stand-in exiting before it draws' >&2\nexit 1\n"

    def test_a_binary_exiting_with_an_error_before_it_draws_fails_the_popup_as_a_crash_does(self) -> None:
        self.assertTheWaitsEndFailsThePopup()


class LauncherSourceChangeWithPopupTest(LiveLeaderChordTestCase):
    """A launcher source file changing while the Which-key popup shows, its binary this checkout's release build."""

    which_key = WHICH_KEY_BUILD

    def copy(self, root: Path) -> Path:
        return launcher_copy(root)

    def test_the_next_key_closes_the_popup_and_cancels_the_chord_with_no_error(self) -> None:
        target, received = self.recorder_pane()
        hooks = window_hooks(self.kitty, target)
        windows = self.kitty.window_ids()
        popup = self.open_popup()
        chords = self.scratch / "scripts" / "leader_chord" / "chords.py"
        changed = f"{chords.read_text()}\n# changed while the Which-key popup shows\n"

        # z reaches the copy loaded afresh, which holds no chord: it runs nothing.
        self.kitty.dispatch_keys([Write(chords, changed), KeyPress.typing("z")])

        self.assertPopupGone(popup)
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows, "an error window opened")
        self.assertEqual(window_hooks(self.kitty, target), hooks, "a hook left on the Target window")
        self.kitty.dispatch_keys([FOCUSED, KeyPress.typing("x")])  # a root chord key: no mode is left
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("y")])
        self.assertEqual(self.leaves(), [("y", target)])
        self.assertLogClean(self.kitty)


if __name__ == "__main__":
    unittest.main()

"""The launcher's side of the Which-key popup, against the fake kitty and its fake timer: the press starts the wait
and each key the chord stays pending on starts it again, the popup is asked for once, only when the timer expires with
the chord still pending, it opens through the float host with the level the chord is at written on its pipe, and every
ending of the chord closes that pipe."""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import json
import os
import signal
import sys
import tempfile
import unittest
from collections.abc import Callable, Generator
from functools import partial
from pathlib import Path
from types import FrameType, ModuleType
from typing import Final
from unittest import mock

import float_fakes
from float_fakes import OVERLAY_ID
from kitty_float.host import FLOAT_MARK, GAVE_WAY_MARK, KittyInternalsMissing, KittyWindow
from kitty_float.spawn import INSTALL
from kitty_workspaces.snapshot_fakes import kitty_tab
from leader_chord import launcher, popup
from leader_chord.chords import Chords, ChordSource
from leader_chord.level import REPORT_VAR, VERSION, Level, NumberedCounts, Row, Section, encode
from leader_chord.live_counts import kitty_counts
from leader_chord.mode import UNKNOWN_KEY_SILENT
from leader_chord.popup import LevelPipe, PopupWorld, exited_message
from leader_chord.popup_wait import WAIT_S, PopupWait, Timer
from leader_chord.trace import Tracing
from leader_chord_fakes import (
    CLOCKS,
    ENDING_KEYS,
    ERROR_TITLE,
    MISSING_BINARY,
    MODE_NAME,
    MS_NS,
    OTHER_ID,
    PALETTE,
    PALETTE_KIND,
    REPO,
    TARGET_ID,
    ChordBoss,
    Kitty,
    MemoryChords,
    RecordingCounts,
    TabBarTabManager,
    chord_spec_file,
    global_close_watcher,
    hooks,
    level_fixture,
    lines_of,
    picker_kitten,
)
from leader_chord_kitten import LEADER_KEY
from pickers.json_object import JsonObject

# The repo root on sys.path, so the Chord spec's numbered sections import as test_nav imports them.
sys.path.insert(0, str(REPO))
from kittens.which_key_spec import GOTO_TAB

SPEC: Final = [
    {"key": "z", "action": "close_window", "desc": "close", "section": "Windows"},
    {"key": "bar", "action": "launch --location=vsplit", "desc": "split", "section": "Windows"},
    {"key": "g", "group": "+go", "children": [{"key": "o", "action": "goto_tab 1", "desc": "tab 1"}]},
]
"""Two root leaves in a section, and a prefix whose key `o` is a typo at the root."""
BOUND_S: Final = 5
"""How long a test of a pipe that would block may take before it counts as blocked."""
ROUNDS: Final = 5
"""How many times a test runs every ending of a chord with the popup showing."""
LAUNCHER_STAMPS: Final = {"wait_ended_us": 1000, "asked_us": 2000, "opened_us": 3000}
"""The launcher's stamps in a traced chord's `popup` part, on the trace tests' clock (1 ms later at every read): the
press read at 1 ms, then the wait's end, the ask for the overlay and the overlay opened."""


class _Blocked(Exception):
    """The launcher blocked kitty's main thread: BOUND_S passed."""


def _blocked(_signum: int, _frame: FrameType | None) -> None:
    raise _Blocked


@contextlib.contextmanager
def _within_bound() -> Generator[None]:
    """Raise _Blocked in the block once BOUND_S has passed: the launcher blocked kitty's main thread."""
    previous = signal.signal(signal.SIGALRM, _blocked)
    signal.alarm(BOUND_S)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _is_open(fd: int) -> bool:
    try:
        os.fstat(fd)
    except OSError:
        return False
    return True


class PopupTestCase(unittest.TestCase):
    chords: Chords

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory(prefix="leader-chord-popup-test-") as scratch:
            cls.chords = chord_spec_file(Path(scratch), SPEC).load()

    def setUp(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-popup-test-")))
        self.binary = scratch / "kitty-which-key"
        self.binary.write_text("#!/bin/sh\n")
        self.binary.chmod(0o755)
        self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
        self.root_level = encode(self.chords.level(TARGET_ID, (), self.chords.trie))

    def traced(self, kitty: Kitty) -> Path:
        """`kitty` tracing, on a clock 1 ms later at every read, to a fresh log; the log."""
        log = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-popup-test-"))) / "trace"
        kitty.traced = (itertools.count(MS_NS, MS_NS).__next__, log)
        return log

    def installed(self, kitty: Kitty) -> Kitty:
        """`kitty`, the popup's binary installed."""
        kitty.popups = dataclasses.replace(kitty.popups, binary=self.binary)
        self.addCleanup(kitty.no_fork.close_binary_ends)
        return kitty

    def shown(self) -> Kitty:
        """The fake kitty with a chord pending and its popup showing: pressed, then the wait expired."""
        self.kitty.press()
        self.kitty.timers.expire()
        self.assertEqual(len(self.kitty.no_fork.binary_ends), 1, self.kitty.boss.errors)
        return self.kitty

    def shown_in_a_picker(self) -> Kitty:
        """The fake kitty with the Command palette open and kitty's active window, the Leader key pressed in it, kitty
        having removed it, and the popup showing."""
        kitty = self.kitty
        _ = kitty.floats.open(PALETTE_KIND)
        kitty.boss.active_window_id = OVERLAY_ID  # the Picker is kitty's active window
        kitty.press_in(OVERLAY_ID)
        kitty.close_marked()  # kitty removes the Picker that gave way
        kitty.timers.expire()
        self.assertEqual(len(kitty.no_fork.binary_ends), 1, "the popup shows")
        return kitty

    @staticmethod
    def opens_a_picker(kitty: Kitty, action: str) -> list[KittyWindow | None]:
        """`action` as the Pickers' kitten: the Command palette claims the window it runs against; what each open
        answered."""
        opened: list[KittyWindow | None] = []
        open_palette = picker_kitten(kitty, PALETTE_KIND)
        kitty.boss.kittens[action] = lambda window: opened.append(open_palette(window))
        return opened

    def floating(self, *, installed: bool = True) -> Kitty:
        """A fake kitty, the binary installed unless `installed` is False, with a chord pressed in a tab that floats
        something."""
        kitty = Kitty(MemoryChords(self.chords))
        if installed:
            kitty = self.installed(kitty)
        float_overlay = kitty.floats.open(gives_way_to_leader_chord=False)
        assert float_overlay is not None
        kitty.press_in(TARGET_ID)
        return kitty

    def binary_reads(self, kitty: Kitty) -> bytes | None:
        """What the popup's binary reads from its pipe now: the bytes waiting, b"" at end-of-file, None while the pipe
        is open with nothing waiting."""
        (end,) = kitty.no_fork.binary_ends
        os.set_blocking(end, False)
        try:
            return os.read(end, 1 << 16)
        except BlockingIOError:
            return None

    def assertPopupOpenedOnce(self, kitty: Kitty, level: bytes) -> None:
        """One overlay launched, running the binary, `level` written on its pipe, nothing more."""
        self.assertEqual([args[-1] for args in kitty.floats.launched], [str(self.binary)])
        (args,) = kitty.floats.launched
        self.assertEqual([arg for arg in args if arg.startswith("--cwd")], [], "kitty asked for no directory")
        self.assertEqual(self.binary_reads(kitty), level)
        self.assertIsNone(self.binary_reads(kitty))

    def fill(self, fd: int) -> None:
        """Fill the pipe whose non-blocking write end is `fd`, as a binary that stopped reading leaves it. Fails at once
        while `fd` is blocking (no popup took it, or the launcher left it blocking): filling it would wait for ever."""
        self.assertFalse(os.get_blocking(fd), "the launcher's end of the pipe is blocking")
        with self.assertRaises(BlockingIOError):
            for _ in range(1 << 16):  # bounded: the pipe's buffer fills long before
                os.write(fd, b"x" * 4096)

    def level_change_into_a_full_pipe(self) -> tuple[float_fakes.FakeWindow, set[int]]:
        """A press, the popup showing the root level on a pipe the binary then stops reading until it is full, and a
        level change, which the launcher must hear without waiting (within BOUND_S): the popup's overlay, and the fds
        expected open once the launcher has closed both its ends of the pipe."""
        read, write = os.pipe()
        held = os.dup(write)  # shares the launcher's end, made non-blocking by it
        try:
            self.kitty.press()
            fds = self.open_fds() - {read, write, held}
            with mock.patch.object(popup.os, "pipe", return_value=(read, write)):
                self.kitty.timers.expire()
            overlay = self.kitty.window(OVERLAY_ID)
            self.assertEqual(self.binary_reads(self.kitty), self.root_level)
            self.fill(held)
            with _within_bound():
                self.kitty.type("g")
        finally:
            os.close(held)
        return overlay, fds

    def assertNoPopup(self, kitty: Kitty) -> None:
        self.assertEqual((kitty.floats.launched, kitty.no_fork.binary_ends), ([], []))

    def open_fds(self) -> set[int]:
        """The fds open in this process, less the one the listing itself used."""
        return {fd for fd in map(int, os.listdir("/proc/self/fd")) if _is_open(fd)}


_FOCUS_LOSSES: Final[dict[str, tuple[Callable[[Kitty], None], int]]] = {
    "a click on another pane": (lambda kitty: kitty.move_focus(OTHER_ID), OTHER_ID),
    # kitty's hit test finds the pane under the box first and hands it focus (kitty/mouse.c:949, :1152-1158)
    "a click on the box": (lambda kitty: kitty.move_focus(TARGET_ID), TARGET_ID),
    # kitty hands a key to its active window still, the overlay: no mode reads it as a chord key
    "another app taking focus": (lambda kitty: kitty.os_window_focus(False), OVERLAY_ID),
}
"""Each focus loss of the popup's overlay, with the window the next key reaches."""


def _typed(key: str) -> Callable[[Kitty], None]:
    return lambda kitty: kitty.type(key)


def _leaf_run(kitty: Kitty) -> None:
    kitty.type("z")
    kitty.close_marked()


def _press_while_held(kitty: Kitty) -> None:
    """The kitten's press with the popup showing; the binary then exits and the next chord ends with Esc."""
    kitty.press()
    kitty.popup_binary_exits()
    kitty.type("escape")


_ENDINGS_SHOWN: Final[dict[str, Callable[[Kitty], object]]] = {
    **{key: _typed(key) for key in (*ENDING_KEYS, "ctrl+t")},
    "a root leaf": _leaf_run,
    "end_chord": lambda kitty: kitty.launcher.end_chord(kitty.boss),
    **{label: lose_focus for label, (lose_focus, _focused) in _FOCUS_LOSSES.items()},
    "the popup's binary exiting": Kitty.popup_binary_exits,
    "a press while held": _press_while_held,
}
"""The ways a chord with the popup showing ends: each ending key, a kitty shortcut (ctrl+t), a root leaf, end_chord,
each focus loss of the overlay, the overlay closing unasked and a press."""


def _ready_for_the_next_press(kitty: Kitty) -> None:
    """After a chord ended with its popup showing: the popup's binary exits once it read end-of-file, focus goes back
    to the Target window and the binary's ends close, as kitty leaves them before the next press."""
    if OVERLAY_ID in kitty.boss.window_id_map:  # the binary read end-of-file and exits
        kitty.popup_binary_exits()
    if kitty.active != TARGET_ID:
        kitty.move_focus(TARGET_ID)
    kitty.no_fork.close_binary_ends()


class WaitTest(PopupTestCase):
    def test_the_press_starts_one_wait_of_100_ms_and_opens_nothing(self) -> None:
        self.kitty.press()

        self.assertEqual(self.kitty.timers.started, [WAIT_S])
        self.assertEqual(WAIT_S, 0.1)
        self.assertNoPopup(self.kitty)

    def test_the_wait_expiring_with_the_chord_pending_opens_the_popup_once_showing_the_root_level(self) -> None:
        kitty = self.shown()

        kitty.timers.expire()  # nothing is left running: no second popup

        self.assertPopupOpenedOnce(kitty, self.root_level)
        self.assertEqual(len(kitty.stack), 1, "the chord is still pending")
        self.assertEqual(kitty.boss.errors, [])

    def test_a_kitty_shortcut_before_the_wait_expires_ends_the_chord_and_its_wait(self) -> None:
        self.kitty.boss.mappings.map("ctrl+t", "new_tab")
        self.kitty.press()

        self.kitty.type("ctrl+t")
        self.kitty.timers.expire()

        self.assertEqual(self.kitty.boss.ran, [("new_tab", self.kitty.target)])
        self.assertNoPopup(self.kitty)

    def test_an_expiry_kitty_queued_before_the_chord_ended_opens_nothing(self) -> None:
        endings: dict[str, Callable[[Kitty], None]] = {
            "Esc": lambda kitty: kitty.type("escape"),
            "focus loss": lambda kitty: kitty.move_focus(OTHER_ID),
            "Target window closing": lambda kitty: kitty.close_window(TARGET_ID),
        }
        for label, end in endings.items():
            with self.subTest(ending=label):
                kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty.press()
                ((timer_id, (callback, _interval)),) = kitty.timers.running.items()

                end(kitty)
                callback(timer_id)  # kitty had already queued the call

                self.assertEqual((kitty.stack, kitty.timers.running), ([], {}))
                self.assertNoPopup(kitty)

    def test_an_expiry_reaching_a_launcher_copy_replaced_mid_chord_opens_nothing(self) -> None:
        self.kitty.press()

        with mock.patch.dict(sys.modules, {"leader_chord.launcher": ModuleType("leader_chord.launcher")}):
            self.kitty.timers.expire()

        self.assertNoPopup(self.kitty)

    def test_a_show_from_an_earlier_chords_wait_opens_nothing_for_the_chord_pending_now(self) -> None:
        waits: list[tuple[PopupWait, Callable[[PopupWait], None]]] = []

        def recorded(timer: Timer, show: Callable[[PopupWait], None]) -> PopupWait:
            wait = PopupWait(timer, show)
            waits.append((wait, show))
            return wait

        with mock.patch.object(launcher, "PopupWait", recorded):
            self.kitty.press()
            self.kitty.type("escape")
            self.kitty.press()
        (earlier, show), _pending = waits

        show(earlier)  # as only a wait asking for the popup after its chord ended would

        self.assertNoPopup(self.kitty)
        self.kitty.timers.expire()
        self.assertPopupOpenedOnce(self.kitty, self.root_level)


class ShownTest(PopupTestCase):
    def test_the_popup_takes_focus_from_the_target_window(self) -> None:
        kitty = self.shown()

        self.assertEqual(kitty.active, OVERLAY_ID)
        self.assertFalse(kitty.target.is_focused)

    def test_each_ending_of_the_chord_closes_the_pipe_so_the_binary_reads_end_of_file(self) -> None:
        self.kitty.boss.mappings.map("ctrl+t", "new_tab")
        endings: dict[str, Callable[[Kitty], object]] = {
            **_ENDINGS_SHOWN,
            "the Target window closing": lambda kitty: kitty.close_window(TARGET_ID),
        }
        for label, end in endings.items():
            with self.subTest(ending=label):
                kitty = Kitty(MemoryChords(self.chords))
                kitty.boss.mappings.map("ctrl+t", "new_tab")
                self.kitty = self.installed(kitty)
                self.shown()
                self.assertEqual(self.binary_reads(kitty), self.root_level)

                _ = end(kitty)

                self.assertEqual(self.binary_reads(kitty), b"")

    def test_the_target_window_closing_still_ends_the_chord(self) -> None:
        kitty = self.shown()

        kitty.close_window(TARGET_ID)

        self.assertEqual(kitty.stack, [])


TYPOS: Final = {"a chord key unbound at the root": "o", "a key the Chord spec uses nowhere": "q"}
"""One typo of each kind: `o` (bound only under `g`) reaches the launcher, `q` only kitty's rule for the mode."""


class TypoBellTest(PopupTestCase):
    """A typo of either kind rings the bell once the popup shows, through kitty's Mappings.ring_bell, and is silent
    before; the chord stays pending and the popup is sent nothing."""

    def fresh_shown(self) -> Kitty:
        """A fresh fake kitty with a chord pending and its popup showing the root level, already read."""
        kitty = Kitty(MemoryChords(self.chords))
        kitty.boss.mappings.map("ctrl+t", "new_tab")
        self.kitty = self.installed(kitty)
        _ = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)
        return kitty

    def assertPendingWithThePopupAsItWas(self, kitty: Kitty, mode: object) -> None:
        """The chord still pending on `mode`, its popup open and sent nothing, nothing run and nothing at the Target
        window's program; then the root leaf `z` runs against the Target window."""
        self.assertEqual(kitty.stack, [mode])
        self.assertIsNone(self.binary_reads(kitty), "no level sent and the pipe still open")
        self.assertEqual((kitty.active, kitty.program, kitty.boss.ran, kitty.boss.errors), (OVERLAY_ID, [], [], []))
        _leaf_run(kitty)
        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target)])

    def test_with_the_popup_showing_either_kind_rings_one_bell_and_the_chord_stays_pending_the_popup_as_it_was(
        self,
    ) -> None:
        for kind, typo in TYPOS.items():
            with self.subTest(kind=kind):
                kitty = self.fresh_shown()
                (mode,) = kitty.stack

                kitty.type(typo)

                self.assertEqual(kitty.boss.mappings.bells, 1)
                self.assertPendingWithThePopupAsItWas(kitty, mode)

    def test_with_the_popup_refused_over_a_tab_floating_something_either_kind_stays_silent(self) -> None:
        kitty = self.floating()
        kitty.timers.expire()

        kitty.type(*TYPOS.values())

        self.assertEqual((kitty.boss.mappings.bells, len(kitty.stack)), (0, 1))

    def test_after_a_level_change_with_the_popup_showing_a_typo_of_either_kind_still_rings(self) -> None:
        kitty = self.fresh_shown()
        (mode,) = kitty.stack

        kitty.type("g", "z", "q")  # below `g`, the root leaf `z` is a chord key unbound at the level
        self.assertEqual(kitty.boss.mappings.bells, 2)
        kitty.type("backspace", "o", "q")  # back at the root, `o` is unbound again
        self.assertEqual(kitty.boss.mappings.bells, 4)

        # each level change sent its level; the typos sent nothing more
        self.assertEqual(self.binary_reads(kitty), level_of(self.chords, "g") + self.root_level)
        self.assertPendingWithThePopupAsItWas(kitty, mode)

    def test_with_the_popup_showing_no_bell_rings_for_a_chord_key_esc_backspace_a_leader_key_or_a_kitty_shortcut(
        self,
    ) -> None:
        presses: dict[str, tuple[str, ...]] = {
            "a prefix": ("g",),
            "a root leaf": ("z",),
            "a leaf below a prefix": ("g", "o"),
            "Backspace below the root": ("g", "backspace"),
            **{key: (key,) for key in (*ENDING_KEYS, "ctrl+t")},
        }
        for label, keys in presses.items():
            with self.subTest(keys=label):
                kitty = self.fresh_shown()

                kitty.type(*keys)
                kitty.close_marked()

                self.assertEqual(kitty.boss.mappings.bells, 0)

    def test_after_many_chords_ending_every_way_the_kept_mode_is_silent_again_and_each_press_pushes_it_silent(
        self,
    ) -> None:
        kitty = self.kitty
        kitty.boss.mappings.map("ctrl+t", "new_tab")
        kitty.press()
        (mode,) = kitty.stack
        kitty.type("escape")

        for _ in range(ROUNDS):
            for ending, end in _ENDINGS_SHOWN.items():
                bells = kitty.boss.mappings.bells
                kitty.press()
                self.assertEqual(kitty.stack, [mode], "the kept mode")
                self.assertEqual(mode.on_unknown, UNKNOWN_KEY_SILENT, ending)
                kitty.type("q")
                self.assertEqual(kitty.boss.mappings.bells, bells, f"silent at the press after {ending}")
                kitty.timers.expire()
                kitty.type("q")
                self.assertEqual(kitty.boss.mappings.bells, bells + 1, "ringing once the popup shows")

                _ = end(kitty)

                self.assertEqual(mode.on_unknown, UNKNOWN_KEY_SILENT, ending)
                _ready_for_the_next_press(kitty)

    def test_a_chord_whose_mode_something_else_took_off_with_the_popup_showing_leaves_the_next_press_silent(
        self,
    ) -> None:
        kitty = self.fresh_shown()
        (mode,) = kitty.stack
        kitty.stack.clear()  # kitty cleared its modes: the chord is still held, its mode off kitty's stack

        kitty.press()  # ends the held chord (Launcher._end_held)
        kitty.type("q")

        self.assertEqual((kitty.stack, mode.on_unknown, kitty.boss.mappings.bells), ([mode], UNKNOWN_KEY_SILENT, 0))


class NoPopupTest(PopupTestCase):
    def test_with_the_tab_floating_something_the_wait_opens_nothing_and_the_float_stays(self) -> None:
        for installed in (True, False):  # the tab floating something wins over a missing binary
            with self.subTest(installed=installed):
                kitty = self.floating(installed=installed)
                launched = list(kitty.floats.launched)

                kitty.timers.expire()

                self.assertEqual(
                    (kitty.floats.launched, kitty.no_fork.binary_ends, kitty.boss.closing, kitty.boss.errors),
                    (launched, [], [], []),
                )
                self.assertEqual(len(kitty.stack), 1, "the chord is still pending")


class FailedOpenTest(PopupTestCase):
    def assertEndedFailedShowing(self, message: str, fds: set[int]) -> None:
        """The chord ended with the popup's failure in kitty's error window, its mode off and no fd left open."""
        (title, shown) = self.kitty.boss.errors[0]
        self.assertEqual((title, len(self.kitty.boss.errors)), (ERROR_TITLE, 1))
        self.assertIn(message, shown)
        self.assertEqual(self.kitty.stack, [])
        self.assertEqual(self.open_fds() - set(self.kitty.no_fork.binary_ends), fds)

    def test_a_pipe_that_would_block_fails_the_popup_without_blocking_kittys_main_thread(self) -> None:
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        os.set_blocking(write, False)
        self.fill(write)
        self.kitty.press()
        fds = self.open_fds()
        with _within_bound(), mock.patch.object(popup.os, "pipe", return_value=(os.dup(read), write)):
            self.kitty.timers.expire()

        self.assertNoPopup(self.kitty)
        self.assertEndedFailedShowing("BlockingIOError", fds - {write})  # the launcher took the write end, closed

    def test_kitty_lacking_an_internal_the_popup_relies_on_ends_the_chord_naming_it(self) -> None:
        missing = KittyInternalsMissing("kitty.launch.launch", "the float")

        def world() -> PopupWorld:
            raise missing

        self.kitty.popups = dataclasses.replace(self.kitty.popups, world=world)
        self.kitty.press()
        fds = self.open_fds()

        self.kitty.timers.expire()

        self.assertNoPopup(self.kitty)
        self.assertEndedFailedShowing(str(missing), fds)

    def test_a_launch_that_fails_ends_the_chord_with_its_traceback_and_leaves_no_fd_open(self) -> None:
        def fail(*_args: object) -> None:
            raise RuntimeError("kitty launched nothing on purpose")

        self.kitty.floats.internals = dataclasses.replace(self.kitty.floats.internals, launch=fail)
        self.kitty.press()
        fds = self.open_fds()

        self.kitty.timers.expire()

        self.assertEndedFailedShowing("kitty launched nothing on purpose", fds)
        self.assertEqual(self.binary_reads(self.kitty), self.root_level)
        self.assertEqual(self.binary_reads(self.kitty), b"", "the binary's end of the pipe reads end-of-file")


class LevelPipeTest(unittest.TestCase):
    LEVEL: Final = Level("which-key", (Section(None, (Row("z", "close " * 100, False),)),))

    def setUp(self) -> None:
        self.read, write = os.pipe()
        self.pipe = LevelPipe(write)
        self.addCleanup(self.pipe.close)

    def tearDown(self) -> None:
        with contextlib.suppress(OSError):
            os.close(self.read)

    def test_each_level_sent_is_one_line_the_binary_reads(self) -> None:
        self.pipe.send(self.LEVEL)
        self.pipe.send(self.LEVEL)

        self.assertEqual(os.read(self.read, 1 << 16), encode(self.LEVEL) * 2)

    def test_a_level_the_pipe_cannot_take_now_raises_instead_of_waiting(self) -> None:
        with _within_bound(), self.assertRaises(BlockingIOError):
            for _ in range(1 << 16):  # bounded: the pipe's buffer fills long before
                self.pipe.send(self.LEVEL)

    def test_a_level_sent_once_the_binary_has_gone_raises_broken_pipe(self) -> None:
        os.close(self.read)

        with self.assertRaises(BrokenPipeError):
            self.pipe.send(self.LEVEL)

    def test_closing_twice_closes_once_and_a_closed_pipe_sends_nothing(self) -> None:
        self.pipe.close()
        self.pipe.close()

        self.assertEqual(os.read(self.read, 1), b"")
        with self.assertRaises(ValueError):
            self.pipe.send(self.LEVEL)


def level_of(chords: Chords, *keys: str) -> bytes:
    """The level message of the level of `chords` that `keys` lead to from the root."""
    node = chords.trie
    for key in keys:
        node = node.children[key]
    return encode(chords.level(TARGET_ID, keys, node))


class RestartedWaitTest(PopupTestCase):
    """Each key the chord stays pending on starts the wait again; the popup shows the level the chord is at."""

    def test_a_key_the_chord_stays_pending_on_starts_the_wait_again_and_a_pause_after_it_shows_its_level(
        self,
    ) -> None:
        levels: dict[tuple[str, ...], tuple[str, ...]] = {
            ("o",): (),  # a typo at the root
            ("g",): ("g",),  # a prefix
            ("g", "z"): ("g",),  # a typo below the root
            ("g", "backspace"): (),  # Backspace below the root
        }
        for keys, level in levels.items():
            with self.subTest(keys=keys):
                kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty.press()

                kitty.type(*keys)

                self.assertNoPopup(kitty)
                self.assertEqual(kitty.timers.started, [WAIT_S] * (1 + len(keys)), "each key started a wait")
                self.assertEqual(len(kitty.timers.running), 1)
                kitty.timers.expire()
                self.assertPopupOpenedOnce(kitty, level_of(self.chords, *level))
                self.assertEqual(len(kitty.stack), 1, "the chord is still pending")
                self.assertEqual(kitty.boss.errors, [])

    def test_a_key_that_ends_the_chord_ends_its_wait_with_one_timer_call(self) -> None:
        for keys in (("z",), ("escape",), ("g", "o")):
            with self.subTest(keys=keys):
                kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty.press()

                kitty.type(*keys)
                kitty.timers.expire()

                self.assertEqual(kitty.timers.running, {})
                self.assertEqual(len(kitty.timers.started), len(keys), "the ending key started no wait")
                self.assertEqual(kitty.timers.removed, list(range(1, 1 + len(keys))))
                self.assertNoPopup(kitty)

    def test_once_shown_later_keys_start_no_wait_and_the_popup_stays_up(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        for key in ("g", "z", "backspace", "o"):
            with self.subTest(key=key):
                kitty.type(key)
                kitty.timers.expire()

                self.assertEqual((kitty.timers.started, kitty.timers.running), ([WAIT_S], {}))
                self.assertEqual(len(kitty.floats.launched), 1, "no second popup")
                self.assertNotEqual(self.binary_reads(kitty), b"", "the popup's pipe is still open")
                self.assertEqual(len(kitty.stack), 1, "the chord is still pending")
                self.assertEqual(kitty.boss.errors, [])

    def test_once_the_popup_was_refused_over_a_tab_floating_something_later_keys_start_no_wait(self) -> None:
        kitty = self.floating()
        kitty.timers.expire()

        kitty.type("g")
        kitty.type("backspace")

        self.assertEqual((kitty.timers.started, kitty.timers.running), ([WAIT_S], {}))
        self.assertEqual(kitty.no_fork.binary_ends, [])
        self.assertEqual(len(kitty.stack), 1, "the chord is still pending")


NUMBERED_SPEC: Final = [
    {"key": "z", "action": "close_window", "desc": "close", "section": "Windows"},
    *({"key": str(n), "action": f"goto_tab {n}", "desc": f"tab {n}", "section": GOTO_TAB} for n in range(1, 6)),
    {"key": "0", "action": "goto_tab -1", "desc": "last tab", "section": GOTO_TAB},
    {"key": "g", "group": "+go", "children": [{"key": "o", "action": "goto_tab 1", "desc": "tab 1"}]},
]
"""A root leaf, the Chord spec's numbered "Go to tab" rows up to 5 and its last tab, and a prefix."""
TWO_TABS_ROOT: Final = Level(
    "which-key",
    (
        Section("Windows", (Row("z", "close", False),)),
        Section(GOTO_TAB, (Row("1", "tab 1", False), Row("2", "tab 2", False), Row("0", "last tab", False))),
        Section(None, (Row("g", "+go", True),)),
    ),
)
"""NUMBERED_SPEC's root level with two tabs showing in the tab bar."""


@dataclasses.dataclass
class CountedBoss(ChordBoss):
    """kitty's Boss whose remote control fails the test when called."""

    def call_remote_control(self, self_window: object, args: tuple[str, ...]) -> object:
        raise AssertionError(f"a remote-control query on the popup's path: {self_window!r} {args!r}")


class NumberedRowsPopupTest(PopupTestCase):
    """The popup's numbered rows following the live counts, read only as the launcher builds a level for the popup."""

    counts: RecordingCounts

    @classmethod
    def setUpClass(cls) -> None:
        cls.counts = RecordingCounts(NumberedCounts(2, 0))
        with tempfile.TemporaryDirectory(prefix="leader-chord-popup-test-") as scratch:
            cls.chords = chord_spec_file(Path(scratch), NUMBERED_SPEC, cls.counts).load()

    def setUp(self) -> None:
        super().setUp()
        self.counts.counts = NumberedCounts(2, 0)  # a test may change the shared count source
        self.counts.reads.clear()  # the expected root level was built by reading them

    def test_a_fast_chord_reads_no_counts(self) -> None:
        for keys in (("z",), ("g", "o"), ("5",), ("escape",), ("backspace",), (LEADER_KEY,)):
            with self.subTest(keys=keys):
                kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty.press()

                kitty.type(*keys)
                kitty.timers.expire()

                self.assertEqual(kitty.stack, [], "the chord ended")
                self.assertEqual(self.counts.reads, [])

    def test_the_wait_expiring_reads_the_counts_once_and_sends_the_root_level_without_the_rows_beyond_them(
        self,
    ) -> None:
        kitty = self.shown()

        self.assertEqual(self.counts.reads, [TARGET_ID])
        self.assertEqual(self.binary_reads(kitty), encode(TWO_TABS_ROOT))

    def test_each_level_sent_on_a_level_change_reads_the_counts_at_that_moment(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), encode(TWO_TABS_ROOT))

        kitty.type("g")
        self.counts.counts = NumberedCounts(1, 0)  # a tab closed meanwhile
        kitty.type("backspace")

        sent = self.binary_reads(kitty)
        self.assertEqual(self.counts.reads, [TARGET_ID] * 3, "once at the open, once per level sent")
        one_tab = encode(self.chords.level(TARGET_ID, (), self.chords.trie))
        self.assertNotEqual(one_tab, encode(TWO_TABS_ROOT))
        self.assertEqual(sent, level_of(self.chords, "g") + one_tab)

    def test_the_counts_are_the_target_windows_os_window_while_kitty_acts_on_another(self) -> None:
        kitty = self.installed(Kitty(MemoryChords(self.chords)))
        acting = TabBarTabManager([kitty_tab(n, "", n) for n in range(1, 5)], None)
        kitty.boss.os_window_map = {1: acting, 2: TabBarTabManager([kitty_tab(5, "", 5), kitty_tab(6, "", 6)], None)}
        kitty.boss.active_tab_manager = acting  # kitty acts on the first OS window, with four tabs shown
        kitty.target.os_window_id = 2  # the chord's Target window is in the second, with two
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        kitty.source = dataclasses.replace(
            chord_spec_file(scratch, NUMBERED_SPEC), counts=partial(kitty_counts, kitty.boss)
        )

        kitty.press()
        kitty.timers.expire()

        self.assertEqual(self.binary_reads(kitty), encode(TWO_TABS_ROOT))

    def test_the_key_of_a_go_to_tab_row_the_popup_leaves_out_runs_its_chord_as_any_key_does(self) -> None:
        kitty = self.shown()

        kitty.type("5")
        kitty.close_marked()

        self.assertEqual(kitty.boss.ran, [("goto_tab 5", kitty.target)])
        self.assertEqual(kitty.stack, [])
        self.assertEqual(self.binary_reads(kitty), encode(TWO_TABS_ROOT))
        self.assertEqual(self.binary_reads(kitty), b"", "the popup closed")

    def test_the_kittens_count_source_reads_the_kitty_it_was_handed_with_no_remote_control_query(self) -> None:
        tabs = (kitty_tab(1, "", 1), kitty_tab(2, "", 2), kitty_tab(3, "alpha", 3), kitty_tab(4, "beta", 4))
        boss = CountedBoss(
            float_fakes.Kitty().boss.window_id_map,
            os_window_map={1: TabBarTabManager(list(tabs), tabs[0], hidden=frozenset({3, 4}))},
        )
        spec = chord_spec_file(Path(self.enterContext(tempfile.TemporaryDirectory())), NUMBERED_SPEC).spec
        handed: list[ChordSource] = []

        def press(_boss: object, _window_id: int, source: ChordSource, _title: str, _trace: Tracing | None) -> None:
            handed.append(source)

        no_socket = AssertionError("a socket opened on the popup's path")
        with (
            mock.patch.object(launcher, "press_in_kitty", press),
            mock.patch("socket.socket", side_effect=no_socket),
        ):
            ran = launcher.LeaderChordKitten(spec, MODE_NAME, LEADER_KEY, ERROR_TITLE).call(
                boss, TARGET_ID, ["leader_chord_kitten.py"], None
            )
            (source,) = handed
            kitty = self.installed(Kitty(source))
            kitty.press()
            kitty.timers.expire()

        self.assertEqual((ran, boss.errors, kitty.boss.errors), (True, [], []))
        self.assertEqual(self.binary_reads(kitty), encode(TWO_TABS_ROOT))


RUNS_AFTER_CLOSE: Final = (("a leaf", "z", "close_window"), ("a kitty shortcut", "ctrl+t", "new_tab"))
"""Each run with the popup showing: its label, its key, the action it runs."""


class RunAfterCloseTest(PopupTestCase):
    """A leaf or a kitty shortcut pressed with the popup showing: the chord ends at once, and the action runs against
    the Target window once kitty has removed the popup's overlay, on a later tick of kitty's main loop (close_marked),
    through the one run-after-close path (launcher._run_against_target)."""

    def fresh_kitty(self) -> Kitty:
        """A fresh fake kitty as self.kitty, the popup's binary installed and kitty.conf's `ctrl+t new_tab` mapped."""
        self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
        self.kitty.boss.mappings.map("ctrl+t", "new_tab")
        return self.kitty

    @staticmethod
    def seen_as_it_runs(kitty: Kitty, action: str) -> list[tuple[bool, bool, int, bool, bool]]:
        """What `action` sees as it runs, each time: the popup's overlay in kitty's window map, the tab floating it,
        kitty's active window, and whether the Target window is rendered and visible."""
        seen: list[tuple[bool, bool, int, bool, bool]] = []
        kitty.boss.kittens[action] = lambda _target: seen.append(
            (
                OVERLAY_ID in kitty.boss.window_id_map,
                FLOAT_MARK in vars(kitty.floats.tab),
                kitty.active,
                kitty.target.rendered,
                kitty.target.visible,
            )
        )
        return seen

    @staticmethod
    def moves_focus_as_it_runs(kitty: Kitty, action: str) -> None:
        """`action` moves focus to the other pane as it runs, as a new split takes focus."""
        kitty.boss.kittens[action] = lambda _target: kitty.move_focus(OTHER_ID)

    def test_it_ends_the_chord_in_its_keys_call_and_runs_against_the_target_window_once_kitty_removed_the_popup(
        self,
    ) -> None:
        for label, key, action in RUNS_AFTER_CLOSE:
            with self.subTest(run=label):
                before = hooks(self.fresh_kitty().target)
                kitty = self.shown()
                overlay = kitty.window(OVERLAY_ID)
                self.assertEqual(self.binary_reads(kitty), self.root_level)

                kitty.type(key)

                self.assertEqual(kitty.boss.ran, [], "nothing runs while the popup's overlay is kitty's active window")
                self.assertEqual(kitty.stack, [])
                self.assertEqual(self.binary_reads(kitty), b"", "the popup's pipe stayed open")
                self.assertEqual(
                    (hooks(overlay), hooks(kitty.target)), (([], []), before), "a hook left as kitty closes it"
                )
                self.assertEqual(kitty.boss.closing, [overlay])
                kitty.close_marked()
                self.assertEqual(kitty.boss.ran, [(action, kitty.target)])
                self.assertEqual(kitty.boss.stack_depths, [0])
                self.assertEqual(kitty.boss.errors, [])

    def test_when_it_runs_the_popup_is_gone_and_the_target_window_shows_as_kittys_active_window(self) -> None:
        for label, key, action in RUNS_AFTER_CLOSE:
            with self.subTest(run=label):
                _ = self.fresh_kitty()
                kitty = self.shown()
                seen = self.seen_as_it_runs(kitty, action)

                kitty.type(key)
                kitty.close_marked()

                self.assertEqual(seen, [(False, False, TARGET_ID, True, True)])
                self.assertEqual(kitty.boss.errors, [])

    def test_a_target_window_closed_before_it_ran_is_named_in_kittys_error_window_and_nothing_runs(self) -> None:
        for label, key, action in RUNS_AFTER_CLOSE:
            with self.subTest(run=label):
                _ = self.fresh_kitty()
                kitty = self.shown()

                kitty.type(key)
                kitty.close_window(TARGET_ID)
                kitty.close_marked()

                self.assertEqual(
                    kitty.boss.errors,
                    [(ERROR_TITLE, f"The Target window (id {TARGET_ID}) closed before `{action}` could run.")],
                )
                self.assertEqual(kitty.boss.ran, [])

    def test_opening_a_picker_opens_it_over_the_target_window_on_a_clean_stack_not_in_the_popups_place(self) -> None:
        for label, key, action in RUNS_AFTER_CLOSE:
            with self.subTest(run=label):
                _ = self.fresh_kitty()
                kitty = self.shown()
                opened = self.opens_a_picker(kitty, action)

                kitty.type(key)
                kitty.close_marked()

                self.assertEqual(kitty.boss.stack_depths, [0])
                (picker,) = opened
                self.assertIsNotNone(picker, "the Picker claimed the Target window itself: the tab floated nothing")
                self.assertIn(f"--next-to=id:{TARGET_ID}", kitty.floats.launched[-1])
                self.assertEqual(kitty.boss.errors, [])

    def test_once_it_ran_moving_focus_ends_nothing_and_the_target_window_holds_no_hook_of_the_chord(self) -> None:
        for label, key, action in RUNS_AFTER_CLOSE:
            with self.subTest(run=label):
                target = self.fresh_kitty().target
                before = hooks(target)
                kitty = self.shown()
                self.moves_focus_as_it_runs(kitty, action)

                kitty.type(key)
                kitty.close_marked()
                kitty.move_focus(TARGET_ID)

                self.assertEqual(hooks(target), before)
                self.assertEqual(kitty.boss.ran, [(action, target)])
                self.assertEqual(kitty.boss.errors, [])


class LeafAfterCloseTest(PopupTestCase):
    """A leaf pressed with the popup showing: the chord ends at once, and the leaf's action runs against the Target
    window once kitty has removed the popup's overlay, on a later tick of kitty's main loop (close_marked)."""

    def test_a_failing_leaf_shows_in_kittys_error_window_once_it_ran(self) -> None:
        failures: dict[str, Callable[[ChordBoss], None]] = {
            "kitty ran nothing for `close_window`": lambda boss: setattr(boss, "consumed", False),
            "raised on purpose": lambda boss: setattr(boss, "failure", RuntimeError("raised on purpose")),
        }
        for message, fail in failures.items():
            with self.subTest(message=message):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty = self.shown()
                fail(kitty.boss)

                kitty.type("z")
                self.assertEqual(kitty.boss.errors, [], "nothing ran yet")
                kitty.close_marked()

                ((title, shown),) = kitty.boss.errors
                self.assertEqual(title, ERROR_TITLE)
                self.assertIn(message, shown)
                self.assertEqual(kitty.stack, [])

    def test_the_leaf_opening_the_picker_that_gave_way_at_the_press_opens_nothing(self) -> None:
        kitty = self.shown_in_a_picker()
        opened = self.opens_a_picker(kitty, "close_window")

        kitty.type("z")
        kitty.close_marked()

        self.assertEqual(opened, [None])
        self.assertEqual(len(kitty.floats.launched), 2, "the Picker, then the popup: no second Picker")
        self.assertNotIn(FLOAT_MARK, vars(kitty.floats.tab))
        self.assertNotIn(GAVE_WAY_MARK, vars(kitty.target))
        self.assertEqual(kitty.boss.errors, [])

    def traced_leaf(self, log: Path, before_the_run: Callable[[Kitty], None]) -> JsonObject:
        """The one trace line, parsed, of a chord traced to `log` on a clock 1 ms later at every read: the popup shown,
        `z` typed, `before_the_run` done, then kitty removes the popup and the leaf runs, reading the clock itself."""
        reads = itertools.count(MS_NS, MS_NS)
        self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
        self.kitty.traced = (reads.__next__, log)
        kitty = self.shown()
        kitty.boss.kittens["close_window"] = lambda _target: next(reads)  # the leaf's own work, later

        kitty.type("z")
        self.assertFalse(log.exists(), "no line before the leaf ran")
        before_the_run(kitty)
        kitty.close_marked()

        (line,) = lines_of(log)
        return line

    def test_the_trace_line_is_written_as_the_leaf_has_run_its_end_stamped_as_the_mode_came_off(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-popup-test-")))
        endings: dict[str, Callable[[Kitty], None]] = {
            "ran": lambda _kitty: None,
            "failed": lambda kitty: setattr(kitty.boss, "consumed", False),
            "cancelled": lambda kitty: kitty.close_window(TARGET_ID),
        }
        for word, before_the_run in endings.items():
            with self.subTest(end=word):
                self.assertEqual(
                    self.traced_leaf(scratch / f"{word}.trace", before_the_run),
                    {
                        "start_ns": MS_NS,
                        "press": True,
                        "keys": [{"key": "z", "us": 4000}],
                        "popup": LAUNCHER_STAMPS,
                        "end_us": 5000,
                        "end": word,
                    },
                )

    def test_after_a_chord_the_missing_binary_failed_a_leaf_with_the_popup_showing_runs_once_it_closed(self) -> None:
        kitty = self.kitty
        log = self.traced(kitty)
        before = hooks(kitty.target)
        self.binary.unlink()  # not installed at the first pause
        kitty.press()
        kitty.timers.expire()
        ((_title, install_error),) = kitty.boss.errors
        self.assertEqual((kitty.stack, hooks(kitty.target)), ([], before), "the failed chord left its mode or a hook")
        self.binary.write_text("#!/bin/sh\n")  # installed before the next chord, the kept mode's popups unchanged
        self.binary.chmod(0o755)
        _ = self.shown()

        kitty.type("z")
        self.assertEqual(kitty.boss.ran, [], "nothing runs in the key's call")
        kitty.close_marked()

        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target)])
        self.assertEqual(kitty.boss.errors, [(ERROR_TITLE, install_error)], "no error beyond the first chord's")
        self.assertEqual((kitty.stack, hooks(kitty.target)), ([], before))
        self.assertEqual([line["end"] for line in lines_of(log)], ["failed", "ran"])


class ShortcutAfterCloseTest(PopupTestCase):
    """A kitty shortcut pressed with the popup showing (kitty.conf's `ctrl+t new_tab`, the Command palette's key on
    `ctrl+shift+;`, and `new_window` on `z`, a root leaf's key): the chord ends at once, and the shortcut runs against
    the Target window once kitty has removed the popup's overlay, on a later tick of kitty's main loop (close_marked),
    as kitty runs a root shortcut pressed there."""

    def setUp(self) -> None:
        super().setUp()
        mappings = self.kitty.boss.mappings
        mappings.map("ctrl+t", "new_tab")
        mappings.map("ctrl+shift+;", PALETTE)
        mappings.map("z", "new_window")

    def test_in_a_chord_pressed_in_a_picker_that_pickers_key_opens_it_again_as_with_the_popup_hidden(self) -> None:
        kitty = self.shown_in_a_picker()
        opened = self.opens_a_picker(kitty, PALETTE)

        kitty.type("ctrl+shift+;")
        kitty.close_marked()

        # A kitty shortcut runs as if the chord had not started, where the Picker's chord leaf opens nothing.
        (picker,) = opened
        self.assertIsNotNone(picker, "the Picker's key opened nothing")
        self.assertEqual(len(kitty.floats.launched), 3, "the Picker, the popup, then the Picker again")
        self.assertIn(f"--next-to=id:{TARGET_ID}", kitty.floats.launched[-1])
        self.assertEqual(kitty.boss.errors, [])

    def test_a_chord_key_that_is_also_a_kitty_shortcut_acts_as_the_chord_key_with_the_popup_showing(self) -> None:
        kitty = self.shown()

        kitty.type("z")
        kitty.close_marked()

        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target)])
        self.assertEqual(kitty.boss.errors, [])

    def test_the_trace_line_is_written_cancelled_at_the_shortcuts_key_and_nothing_more_once_it_ran(self) -> None:
        log = self.traced(self.kitty)
        kitty = self.shown()

        kitty.type("ctrl+t")
        line = lines_of(log)
        kitty.close_marked()

        self.assertEqual(
            line,
            [
                {
                    "start_ns": MS_NS,
                    "press": True,
                    "keys": [{"shortcut": "new_tab", "us": 4000}],
                    "popup": LAUNCHER_STAMPS,
                    "end_us": 5000,
                    "end": "cancelled",
                }
            ],
        )
        self.assertEqual(lines_of(log), line)
        self.assertEqual(kitty.boss.ran, [("new_tab", kitty.target)])


class MissingBinaryTest(PopupTestCase):
    """The popup's binary not installed: every pause ends the chord, failed, with kitty's error window naming the
    binary's path and the command that installs it; a chord typed without a pause runs."""

    def assertNotInstalledShown(self, kitty: Kitty, times: int = 1) -> None:
        """kitty's error window shown `times` times, each under the launcher's title, naming the missing binary's path
        and the command that installs it."""
        self.assertEqual(len(kitty.boss.errors), times, kitty.boss.errors)
        for title, message in kitty.boss.errors:
            self.assertEqual(title, ERROR_TITLE)
            self.assertIn(str(MISSING_BINARY), message)
            self.assertIn(INSTALL, message)

    def test_a_pause_ends_the_chord_and_kittys_error_window_names_the_binary_and_the_install_command(self) -> None:
        kitty = Kitty(MemoryChords(self.chords))
        world = kitty.popups.world
        loaded: list[PopupWorld] = []

        def loading_world() -> PopupWorld:
            loaded.append(world())
            return loaded[-1]

        kitty.popups = dataclasses.replace(kitty.popups, world=loading_world)
        kitty.press()
        fds = self.open_fds()

        kitty.timers.expire()

        self.assertNotInstalledShown(kitty)
        self.assertEqual(kitty.stack, [])
        self.assertNoPopup(kitty)
        self.assertEqual(self.open_fds(), fds, "no pipe made")
        self.assertEqual(loaded, [], "kitty's float internals and the no-fork launch never loaded")

    def test_kittys_error_window_taking_focus_finds_nothing_hooked_and_the_chord_ends_failed(self) -> None:
        kitty = Kitty(MemoryChords(self.chords))
        log = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="leader-chord-popup-test-"))) / "trace"
        kitty.traced = (itertools.count(1).__next__, log)
        show_error = kitty.boss.show_error

        def error_window_taking_focus(title: str, msg: str) -> None:
            show_error(title, msg)
            kitty.move_focus(OTHER_ID)  # kitty makes its error window the active window

        before = hooks(kitty.target)
        with mock.patch.object(kitty.boss, "show_error", error_window_taking_focus):
            kitty.press()
            kitty.timers.expire()

        self.assertNotInstalledShown(kitty)
        self.assertEqual(kitty.boss.handling, [None], "a traceback prompt")
        self.assertEqual(hooks(kitty.target), before)
        self.assertEqual(kitty.stack, [])
        self.assertEqual([line["end"] for line in lines_of(log)], ["failed"])

    def test_every_pause_shows_the_error_again_at_any_level(self) -> None:
        kitty = Kitty(MemoryChords(self.chords))
        for chord, keys in enumerate(((), ("g",), ())):
            with self.subTest(chord=chord, keys=keys):
                kitty.press()
                kitty.type(*keys)

                kitty.timers.expire()

                self.assertNotInstalledShown(kitty, times=chord + 1)
                self.assertEqual(kitty.stack, [])
        self.assertNoPopup(kitty)

    def test_a_chord_typed_without_a_pause_runs_and_never_looks_for_the_binary(self) -> None:
        kitty = Kitty(MemoryChords(self.chords))
        with (
            mock.patch("os.access", wraps=os.access) as access,
            mock.patch("os.stat", wraps=os.stat) as stat,
            mock.patch("os.lstat", wraps=os.lstat) as lstat,
        ):
            kitty.press()
            kitty.type("z")
            kitty.press()
            kitty.type("g", "o")

        looked = {str(call.args[0]) for mocked in (access, stat, lstat) for call in mocked.call_args_list}
        self.assertNotIn(str(MISSING_BINARY), looked)
        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target), ("goto_tab 1", kitty.target)])
        self.assertEqual((kitty.boss.errors, kitty.stack), ([], []))


class PopupFocusLossTest(PopupTestCase):
    """With the Which-key popup showing, its overlay is the window the chord has focus in: the overlay losing focus or
    closing unasked ends the chord with nothing run, and the launcher's own focus changes end nothing."""

    def assertEndedWithNothingRun(self, kitty: Kitty) -> None:
        """The chord ended: its mode off kitty's stack, the popup's pipe at end-of-file (the popup closes), nothing run
        or shown."""
        self.assertEqual(kitty.stack, [])
        self.assertEqual(self.binary_reads(kitty), b"", "the popup stayed open")
        self.assertEqual((kitty.boss.ran, kitty.boss.closing, kitty.boss.errors), ([], [], []))

    def test_each_focus_loss_of_the_popups_overlay_ends_the_chord_and_the_next_key_reaches_the_focused_program(
        self,
    ) -> None:
        for label, (lose_focus, focused) in _FOCUS_LOSSES.items():
            with self.subTest(focus_loss=label):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty = self.shown()
                self.assertEqual(self.binary_reads(kitty), self.root_level)

                lose_focus(kitty)

                self.assertEndedWithNothingRun(kitty)
                kitty.type("z")
                self.assertEqual(kitty.received[focused], ["z"])
                self.assertEqual(kitty.boss.ran, [])

    def test_opening_the_popup_ends_nothing_though_the_target_window_lost_focus_to_the_overlay(self) -> None:
        kitty = self.shown()

        self.assertFalse(kitty.target.is_focused)
        self.assertEqual(kitty.active, OVERLAY_ID)
        self.assertEqual(len(kitty.stack), 1, "the chord is still pending")
        self.assertEqual(self.binary_reads(kitty), self.root_level)
        self.assertIsNone(self.binary_reads(kitty), "the popup's pipe was closed")
        kitty.type("z")
        kitty.close_marked()
        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target)])

    def test_closing_the_popup_to_run_a_leaf_finds_the_overlay_unhooked_and_the_leaf_runs(self) -> None:
        log = self.traced(self.kitty)
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)
        self.assertEqual([len(hung) for hung in hooks(overlay)], [1, 1], "the popup's overlay carries no hook")

        kitty.type("z")

        self.assertEqual(hooks(overlay), ([], []), "a hook left on the overlay as kitty closes it for the leaf")
        kitty.close_marked()
        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target)])
        self.assertEqual([line["end"] for line in lines_of(log)], ["ran"])

    def test_a_focus_loss_reaching_a_launcher_copy_replaced_mid_chord_ends_its_chord_and_closes_its_popup(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        with mock.patch.dict(sys.modules, {"leader_chord.launcher": ModuleType("leader_chord.launcher")}):
            kitty.move_focus(OTHER_ID)

        self.assertEndedWithNothingRun(kitty)


class PopupHookTest(PopupTestCase):
    """Whatever the launcher hangs on the popup's overlay and the Target window goes as the chord ends, however it
    ends."""

    def test_after_many_chords_with_the_popup_showing_ending_every_way_nothing_is_left_hooked(self) -> None:
        kitty = self.kitty
        kitty.boss.mappings.map("ctrl+t", "new_tab")
        kitty.target.watchers.on_close.append(global_close_watcher)
        before = hooks(kitty.target)
        overlays: list[float_fakes.FakeWindow] = []

        def assertNothingLeftHooked(ending: str) -> None:
            self.assertEqual(kitty.stack, [], ending)
            self.assertEqual(hooks(kitty.target), before, ending)
            self.assertEqual(hooks(kitty.window(OTHER_ID)), ([], []), ending)
            for overlay in overlays:
                self.assertEqual(hooks(overlay), ([], []), ending)

        for _ in range(ROUNDS):
            for ending, end in _ENDINGS_SHOWN.items():
                kitty.press()
                kitty.timers.expire()
                overlay = kitty.window(OVERLAY_ID)
                self.assertFalse(any(overlay is seen for seen in overlays), "no popup opened")
                overlays.append(overlay)

                _ = end(kitty)

                _ready_for_the_next_press(kitty)
                assertNothingLeftHooked(ending)
        kitty.press()
        kitty.timers.expire()
        overlays.append(kitty.window(OVERLAY_ID))
        kitty.close_window(TARGET_ID)
        self.assertEqual((kitty.stack, hooks(overlays[-1])), ([], ([], [])))


# The binary's reports, as it sets them in REPORT_VAR.
REFUSAL_V1: Final = level_fixture("refusal-v1.json").strip()
"""What the binary, of version 1, reports for a level of version 0 (the Rust crate's contract test writes it)."""
MALFORMED: Final = "malformed level: missing field `title` at line 1 column 13"
REFUSED_MALFORMED: Final = json.dumps({"version": VERSION, "error": MALFORMED})
"""What the binary, of the launcher's version, reports for a level missing its title."""
TRACE_REPORT: Final = json.dumps(
    {"version": VERSION, "trace": {"started_us": 500, "ready_us": 1500, "first_frame_us": 2500}}
)
"""The binary's trace report: it started 0.5 ms, found kitty ready 1.5 ms and wrote its first frame 2.5 ms after the
launcher's stamp on its command line."""
BINARY_STAMPS: Final = {"started_us": 2500, "ready_us": 3500, "first_frame_us": 4500}
"""TRACE_REPORT's stamps in the line, after `asked_us` (LAUNCHER_STAMPS)."""


class RefusedLevelTest(PopupTestCase):
    """The popup's binary refusing a level, its report set in REPORT_VAR on the popup's overlay: the chord ends,
    failed, and kitty's error window says why once kitty has removed the overlay."""

    def setUp(self) -> None:
        super().setUp()
        self.log = self.traced(self.kitty)

    def refused(self, report: str) -> str:
        """The popup shown, then `report` set in REPORT_VAR on its overlay, and kitty's next pass of its main loop:
        what kitty's error window shows. Asserts that the chord ended, failed, before kitty removed the overlay, with
        its mode off kitty's stack and its hooks off the Target window, its pipe at end-of-file, the overlay marked
        for close and nothing shown yet; and that, once shown, it shows with no traceback prompt and no fd of the
        popup's is left open."""
        kitty = self.kitty
        before = hooks(kitty.target)
        fds = self.open_fds()
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)
        level_sent = self.binary_reads(kitty)

        overlay.set_user_var(REPORT_VAR, report)

        self.assertEqual(kitty.boss.errors, [], "the error opened over the dying popup")
        self.assertEqual((kitty.stack, hooks(kitty.target)), ([], before))
        self.assertEqual((level_sent is not None, self.binary_reads(kitty)), (True, b""), "the pipe left open")
        self.assertEqual(kitty.boss.closing, [overlay])
        self.assertEqual([line["end"] for line in lines_of(self.log)], ["failed"])
        kitty.close_marked()
        self.assertNotIn(OVERLAY_ID, kitty.boss.window_id_map)
        ((title, shown),) = kitty.boss.errors
        self.assertEqual((title, kitty.boss.handling), (ERROR_TITLE, [None]), "a traceback prompt")
        self.assertEqual(self.open_fds(), fds | set(kitty.no_fork.binary_ends))
        return shown

    def test_a_binary_of_another_version_ends_the_chord_and_kittys_error_window_names_both_versions_and_install(
        self,
    ) -> None:
        with mock.patch("leader_chord.level.VERSION", 0):  # the level sent says version 0; the binary is version 1
            shown = self.refused(REFUSAL_V1)

        self.assertIn("level message version mismatch: level v0, kitty-which-key v1", shown)
        self.assertIn(str(self.binary), shown)
        self.assertIn(INSTALL, shown)

    def test_a_malformed_level_ends_the_chord_and_kittys_error_window_says_what_is_wrong(self) -> None:
        shown = self.refused(REFUSED_MALFORMED)

        self.assertIn(MALFORMED, shown)
        self.assertIn(str(self.binary), shown)
        self.assertNotIn(INSTALL, shown, "installing again mends no malformed level")

    def test_a_report_the_launcher_cannot_read_still_ends_the_chord_and_shows_it(self) -> None:
        shown = self.refused("not json")

        self.assertIn("cannot read", shown)
        self.assertIn("'not json'", shown)

    def test_a_second_report_before_kitty_removed_the_popup_shows_nothing_more(self) -> None:
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)

        overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)
        overlay.set_user_var(REPORT_VAR, "a second report")
        kitty.close_marked()

        ((_title, shown),) = kitty.boss.errors
        self.assertIn(MALFORMED, shown)
        self.assertEqual([line["end"] for line in lines_of(self.log)], ["failed"])

    def test_a_refusal_then_the_binary_exiting_shows_one_error_and_ends_one_chord_failed(self) -> None:
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)

        overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)
        kitty.popup_binary_exits()  # kitty removes the overlay: its close reaches no hook of the ended chord

        ((_title, shown),) = kitty.boss.errors
        self.assertIn(MALFORMED, shown)
        self.assertEqual((kitty.stack, hooks(overlay)), ([], ([], [])))
        self.assertEqual([line["end"] for line in lines_of(self.log)], ["failed"], "the close ended a second chord")

    def test_a_focus_loss_of_the_overlay_after_a_refusal_ends_nothing_more_and_the_error_shows_once(self) -> None:
        for label, (lose_focus, focused) in _FOCUS_LOSSES.items():
            with self.subTest(focus_loss=label):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                self.log = self.traced(self.kitty)
                kitty = self.shown()
                overlay = kitty.window(OVERLAY_ID)
                overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)

                lose_focus(kitty)  # kitty has not yet removed the overlay

                self.assertEqual((kitty.stack, hooks(overlay), kitty.boss.errors), ([], ([], []), []))
                kitty.type("z")
                self.assertEqual(kitty.received[focused], ["z"])
                kitty.close_marked()
                ((_title, shown),) = kitty.boss.errors
                self.assertIn(MALFORMED, shown)
                self.assertEqual(kitty.boss.ran, [])
                self.assertEqual([line["end"] for line in lines_of(self.log)], ["failed"])

    def test_a_report_heard_after_the_chord_ended_shows_nothing(self) -> None:
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)
        kitty.type("escape")

        overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)
        self.assertEqual(kitty.boss.closing, [], "the report asked kitty to close the popup")
        kitty.popup_binary_exits()  # the binary read end-of-file and exited

        self.assertEqual(kitty.boss.errors, [])
        self.assertEqual([line["end"] for line in lines_of(self.log)], ["cancelled"])

    def test_a_report_from_an_earlier_chords_popup_ends_nothing_for_the_chord_pending_now(self) -> None:
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)
        kitty.type("escape")
        kitty.press()

        overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)

        self.assertEqual(kitty.boss.errors, [])
        self.assertEqual(len(kitty.stack), 1, "the chord pending now ended")
        kitty.type("z")
        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target)])

    def test_a_report_from_an_earlier_chords_popup_ends_nothing_while_the_chord_pending_now_shows_its_own(self) -> None:
        kitty = self.shown()
        earlier = list(kitty.window(OVERLAY_ID).watchers.on_set_user_var)  # the earlier popup's float, kept
        kitty.type("escape")
        kitty.popup_binary_exits()
        kitty.press()
        kitty.timers.expire()
        self.assertEqual(len(kitty.no_fork.binary_ends), 2, "the chord pending now shows its own popup")

        for watcher in earlier:  # a report of the earlier popup reaching the launcher this late
            watcher(None, kitty.window(OVERLAY_ID), {"key": REPORT_VAR, "value": REFUSED_MALFORMED})

        self.assertEqual((kitty.boss.errors, kitty.boss.closing), ([], []))
        self.assertEqual(len(kitty.stack), 1, "the chord pending now ended")

    def test_with_another_version_a_chord_typed_without_a_pause_runs_and_opens_nothing(self) -> None:
        kitty = self.kitty
        with mock.patch("leader_chord.level.VERSION", VERSION + 1):
            kitty.press()
            kitty.type("z")
            kitty.press()
            kitty.type("g", "o")

        self.assertEqual(kitty.boss.ran, [("close_window", kitty.target), ("goto_tab 1", kitty.target)])
        self.assertNoPopup(kitty)
        self.assertEqual((kitty.boss.errors, kitty.stack), ([], []))
        self.assertEqual([line["end"] for line in lines_of(self.log)], ["ran", "ran"])


DEVELOPMENT_LINES: Final = {
    "the tab floating something": '{"start_ns":1000000,"press":true,"keys":[{"key":"z","us":149000}],"end_us":149000,'
    '"end":"ran"}\n',
    "the binary not installed": '{"start_ns":1000000,"press":true,"keys":[],"end_us":100000,"end":"failed"}\n',
    "a launch that fails": '{"start_ns":1000000,"press":true,"keys":[],"end_us":100000,"end":"failed"}\n',
}
"""The lines `development`'s launcher (d05213b, before the popup was traced) wrote for chords whose wait ended and
showed no popup, on a clock reading the moment each step happens however often it is read: the press at 1 ms, the
wait ending at 101 ms, then `z` at 150 ms."""


def _floating(kitty: Kitty) -> None:
    _ = kitty.floats.open(gives_way_to_leader_chord=False)


def _not_installed(kitty: Kitty) -> None:
    kitty.popups = dataclasses.replace(kitty.popups, binary=MISSING_BINARY)


_LAUNCH_FAILURE: Final = "kitty launched nothing on purpose"


def _failing_launch(kitty: Kitty) -> None:
    def fail(*_args: object) -> None:
        raise RuntimeError(_LAUNCH_FAILURE)

    kitty.floats.internals = dataclasses.replace(kitty.floats.internals, launch=fail)


_NEVER_OPENED: Final[dict[str, Callable[[Kitty], None]]] = {
    "the tab floating something": _floating,
    "the binary not installed": _not_installed,
    "a launch that fails": _failing_launch,
}
"""Each way a chord's wait ends with no popup opened, arranged on a fake kitty before the press."""


def _trace_report_untraced(kitty: Kitty) -> None:
    """The binary's trace report heard by an untraced popup, which leaves the chord pending; then Esc."""
    kitty.window(OVERLAY_ID).set_user_var(REPORT_VAR, TRACE_REPORT)
    kitty.type("escape")


class _Stopwatch:
    """A clock that reads the moment a test sets, however often it is read."""

    __slots__ = ("at",)

    def __init__(self) -> None:
        self.at = 0

    def read(self) -> int:
        return self.at


class PopupTraceTest(PopupTestCase):
    """A traced chord's line: once the popup opened, a `popup` part before `end_us` with the launcher's stamps and,
    once heard, the binary's report; a chord whose popup never opened writes the line it wrote before; untraced, the
    binary is started without the stamp and no clock is read."""

    def fresh_traced(self) -> Path:
        """A fresh fake kitty, the binary installed, tracing on a clock 1 ms later at every read; its trace log."""
        self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
        return self.traced(self.kitty)

    def test_the_line_carries_the_waits_end_the_open_and_the_binarys_report_in_a_popup_part_before_end_us(self) -> None:
        log = self.fresh_traced()
        kitty = self.shown()
        self.assertEqual(list(kitty.floats.launched[-1][-2:]), [str(self.binary), f"--trace={3 * MS_NS}"])

        kitty.window(OVERLAY_ID).set_user_var(REPORT_VAR, TRACE_REPORT)
        self.assertEqual((kitty.boss.errors, kitty.boss.closing, len(kitty.stack)), ([], [], 1), "the report ended it")
        kitty.type("escape")

        self.assertEqual(
            log.read_text(),
            '{"start_ns":1000000,"press":true,"keys":[{"key":"escape","us":4000}],"popup":{"wait_ended_us":1000,'
            '"asked_us":2000,"opened_us":3000,"started_us":2500,"ready_us":3500,"first_frame_us":4500},"end_us":5000,'
            '"end":"cancelled"}\n',
        )
        (line,) = lines_of(log)
        stamps = line["popup"]
        assert isinstance(stamps, JsonObject)
        first_frame, wait_ended = stamps["first_frame_us"], stamps["wait_ended_us"]
        assert isinstance(first_frame, int)
        assert isinstance(wait_ended, int)
        self.assertEqual(first_frame - wait_ended, 3500, "the wait's end to the first frame, read off the one line")

    def test_an_ending_after_the_report_carries_its_stamps_and_one_before_it_the_launchers_alone(self) -> None:
        endings: dict[str, Callable[[Kitty], None]] = {
            "Esc": lambda kitty: kitty.type("escape"),
            "a leaf": lambda kitty: kitty.type("z"),
            "a focus loss": lambda kitty: kitty.move_focus(OTHER_ID),
            "the binary exiting": lambda kitty: kitty.popup_binary_exits(),
        }
        for label, end in endings.items():
            for reported_first in (True, False):
                with self.subTest(ending=label, reported_first=reported_first):
                    log = self.fresh_traced()
                    kitty = self.shown()
                    overlay = kitty.window(OVERLAY_ID)
                    if reported_first:
                        overlay.set_user_var(REPORT_VAR, TRACE_REPORT)

                    end(kitty)
                    kitty.close_marked()
                    if not reported_first:  # heard after the line was written: dropped
                        overlay.set_user_var(REPORT_VAR, TRACE_REPORT)

                    (line,) = lines_of(log)
                    self.assertEqual(line["popup"], LAUNCHER_STAMPS | (BINARY_STAMPS if reported_first else {}))
                    exited = label == "the binary exiting"
                    errors = [(ERROR_TITLE, exited_message(self.binary))] if exited else []
                    self.assertEqual((kitty.boss.errors, kitty.stack), (errors, []))
                    if exited:
                        self.assertEqual(line["end"], "failed")

    def test_a_refused_popup_has_the_launchers_stamps_and_no_first_frame(self) -> None:
        log = self.fresh_traced()
        kitty = self.shown()

        kitty.window(OVERLAY_ID).set_user_var(REPORT_VAR, REFUSED_MALFORMED)
        kitty.close_marked()

        (line,) = lines_of(log)
        self.assertEqual((line["popup"], line["end"]), (LAUNCHER_STAMPS, "failed"))
        ((_title, shown),) = kitty.boss.errors
        self.assertIn(MALFORMED, shown)

    def test_a_trace_report_the_launcher_cannot_read_costs_the_binarys_stamps_not_the_chord(self) -> None:
        bad = json.dumps({"version": VERSION, "trace": {"started_us": 500, "ready_us": -1, "first_frame_us": 2500}})
        for report in (bad, json.dumps({"version": VERSION, "trace": {"started_us": 500}})):
            with self.subTest(report=report):
                log = self.fresh_traced()
                kitty = self.shown()

                kitty.window(OVERLAY_ID).set_user_var(REPORT_VAR, report)
                self.assertEqual((kitty.boss.errors, len(kitty.stack)), ([], 1), "the chord ended for a diagnostic")
                kitty.type("escape")
                kitty.close_marked()

                (line,) = lines_of(log)
                self.assertEqual((line["popup"], line["end"]), (LAUNCHER_STAMPS, "cancelled"))

    def test_a_chord_whose_popup_never_opened_writes_the_line_development_wrote(self) -> None:
        for label, arrange in _NEVER_OPENED.items():
            with self.subTest(scenario=label):
                log = self.fresh_traced()
                clock = _Stopwatch()
                kitty = self.kitty
                kitty.traced = (clock.read, log)
                arrange(kitty)

                clock.at = 1 * MS_NS
                kitty.press()
                clock.at = 101 * MS_NS
                kitty.timers.expire()
                clock.at = 150 * MS_NS
                kitty.type("z")
                kitty.close_marked()

                self.assertEqual(log.read_text(), DEVELOPMENT_LINES[label])

    def untraced_clocks_raise(self) -> None:
        """Every clock of Python's time module raising for the rest of the test, as the trace is off."""
        for clock in CLOCKS:
            self.enterContext(
                mock.patch(f"time.{clock}", side_effect=AssertionError(f"time.{clock} read with the trace off"))
            )

    def assertErrorsSay(self, kitty: Kitty, says: list[str]) -> None:
        """kitty's error windows, one for each of `says`, in order, each holding its text."""
        self.assertEqual(len(kitty.boss.errors), len(says), kitty.boss.errors)
        for (_title, said), expected in zip(kitty.boss.errors, says, strict=True):
            self.assertIn(expected, said)

    def test_with_the_trace_off_no_path_of_a_shown_chord_reads_a_clock_and_the_binary_gets_no_stamp(self) -> None:
        self.untraced_clocks_raise()
        paths: dict[str, tuple[Callable[[Kitty], None], bool, list[str]]] = {
            # path: (what ends the chord, once the popup shows unless typed without a pause; whether the popup shows;
            # what kitty's error windows say)
            "typed without a pause": (_typed("z"), False, []),
            "Esc": (_typed("escape"), True, []),
            "a leaf": (_typed("z"), True, []),
            "a level change, Backspace, a leaf": (lambda kitty: kitty.type("g", "backspace", "z"), True, []),
            "a kitty shortcut": (_typed("ctrl+t"), True, []),
            "a focus loss": (lambda kitty: kitty.move_focus(OTHER_ID), True, []),
            "the Target window closing": (lambda kitty: kitty.close_window(TARGET_ID), True, []),
            "a refusal": (
                lambda kitty: kitty.window(OVERLAY_ID).set_user_var(REPORT_VAR, REFUSED_MALFORMED),
                True,
                [MALFORMED],
            ),
            "a trace report, untraced": (_trace_report_untraced, True, []),
            "the binary exiting": (Kitty.popup_binary_exits, True, [exited_message(self.binary)]),
        }
        for label, (end, shown, says) in paths.items():
            with self.subTest(path=label):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                self.kitty.boss.mappings.map("ctrl+t", "new_tab")
                kitty = self.shown() if shown else self.kitty
                if not shown:
                    kitty.press()

                end(kitty)
                kitty.close_marked()

                self.assertErrorsSay(kitty, says)
                self.assertEqual(kitty.stack, [])
                launched = [list(args) for args in kitty.floats.launched]
                self.assertEqual([args[-1] for args in launched], [str(self.binary)] if shown else [])
                self.assertEqual([arg for args in launched for arg in args if arg.startswith("--trace")], [])

    def test_with_the_trace_off_a_wait_that_opens_no_popup_reads_no_clock(self) -> None:
        self.untraced_clocks_raise()
        says = {
            "the tab floating something": [],
            "the binary not installed": [str(MISSING_BINARY)],
            "a launch that fails": [_LAUNCH_FAILURE],
        }
        for label, arrange in _NEVER_OPENED.items():
            with self.subTest(scenario=label):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty = self.kitty
                arrange(kitty)

                kitty.press()
                kitty.timers.expire()
                kitty.type("z")
                kitty.close_marked()

                self.assertErrorsSay(kitty, says[label])
                self.assertEqual(kitty.stack, [])


class LevelChangeTest(PopupTestCase):
    """With the popup showing, each key that changes the chord's level sends the popup the new level, one message, at
    once; every other key sends nothing."""

    def test_a_prefix_sends_its_level_once_at_once_with_no_wait(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        kitty.type("g")

        self.assertEqual(self.binary_reads(kitty), level_of(self.chords, "g"))
        self.assertIsNone(self.binary_reads(kitty), "one message")
        self.assertEqual((kitty.timers.started, kitty.timers.running), ([WAIT_S], {}), "no wait")
        self.assertEqual(len(kitty.floats.launched), 1, "the popup shown redraws: no second popup")
        self.assertEqual((len(kitty.stack), kitty.boss.errors), (1, []), "the chord is still pending")

    def test_backspace_below_the_root_sends_the_level_above_once(self) -> None:
        kitty = self.shown()
        kitty.type("g")
        self.assertEqual(self.binary_reads(kitty), self.root_level + level_of(self.chords, "g"))

        kitty.type("backspace")

        self.assertEqual(self.binary_reads(kitty), self.root_level)
        self.assertIsNone(self.binary_reads(kitty), "one message")
        self.assertEqual(len(kitty.stack), 1, "the chord is still pending")

    def test_a_key_that_leaves_the_level_as_it_was_sends_nothing(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        kitty.type("o")  # a typo at the root
        self.assertIsNone(self.binary_reads(kitty))
        kitty.type("g")
        self.assertEqual(self.binary_reads(kitty), level_of(self.chords, "g"))
        kitty.type("z")  # a typo below `g`

        self.assertIsNone(self.binary_reads(kitty))
        self.assertEqual((len(kitty.stack), kitty.boss.errors), (1, []), "the chord is still pending")

    def test_each_level_change_sends_exactly_one_message_in_the_order_of_the_keys(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        kitty.type("o", "g", "z", "backspace", "o", "g")  # `o` and `z` typos where they are typed

        sent = self.binary_reads(kitty)
        assert sent is not None, "nothing sent"
        g_level, root_level = level_of(self.chords, "g").decode(), self.root_level.decode()
        self.assertEqual(sent.decode().splitlines(keepends=True), [g_level, root_level, g_level])
        self.assertEqual((kitty.boss.ran, len(kitty.stack)), ([], 1), "nothing ran, the chord is still pending")

    def test_backspace_at_the_root_ends_the_chord_and_sends_nothing(self) -> None:
        kitty = self.shown()
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        kitty.type("backspace")

        self.assertEqual(self.binary_reads(kitty), b"", "end-of-file, with no level before it")
        self.assertEqual(kitty.stack, [])

    def test_a_level_change_before_the_popup_shows_sends_nothing_and_the_popup_opens_on_the_level_at_the_pause(
        self,
    ) -> None:
        kitty = self.kitty
        kitty.press()
        kitty.type("g", "backspace", "g")

        kitty.timers.expire()

        self.assertPopupOpenedOnce(kitty, level_of(self.chords, "g"))

    def test_a_send_to_a_binary_that_has_gone_closes_the_popup_and_kittys_error_window_says_it_exited(self) -> None:
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)
        kitty.no_fork.close_binary_ends()  # the binary exited; kitty has not yet removed its overlay

        kitty.type("g")

        self.assertEqual((kitty.stack, kitty.boss.closing, kitty.boss.errors), ([], [overlay], []))
        kitty.close_marked()
        ((title, shown),) = kitty.boss.errors
        self.assertEqual((title, kitty.boss.handling), (ERROR_TITLE, [None]), "a traceback prompt")
        self.assertIn(f"{self.binary} exited before the Leader chord ended", shown)
        kitty.type("z")
        self.assertEqual(kitty.boss.ran, [], "no chord is pending")

    def test_a_pipe_that_would_block_closes_the_popup_naming_the_full_pipe_without_blocking_kittys_main_thread(
        self,
    ) -> None:
        overlay, fds = self.level_change_into_a_full_pipe()

        self.assertEqual((self.kitty.stack, self.kitty.boss.closing, self.kitty.boss.errors), ([], [overlay], []))
        left_open = self.open_fds() - set(self.kitty.no_fork.binary_ends)
        self.assertEqual(left_open, fds, "the launcher closed both its ends")
        drained, chunk = b"", None
        for _ in range(1 << 8):  # bounded: the pipe holds 64 KiB, read 64 KiB at a time
            chunk = self.binary_reads(self.kitty)
            if not chunk:
                break
            drained += chunk
        self.assertEqual(chunk, b"", "the binary's end reads end-of-file")
        self.assertNotIn(b"which-key g", drained, "the level that did not fit was not half sent")
        self.kitty.close_marked()
        ((title, shown),) = self.kitty.boss.errors
        self.assertEqual((title, self.kitty.boss.handling), (ERROR_TITLE, [None]), "a traceback prompt")
        self.assertIn(PIPE_FULL, shown)
        self.assertIn(str(self.binary), shown)
        self.assertIn(INSTALL, shown)


EXITED: Final = "exited before the Leader chord ended"
"""What kitty's error window says when the popup's binary exited while its chord was pending."""
PIPE_FULL: Final = "level pipe is full"
"""What kitty's error window says when the popup's pipe could not take a level."""


class PopupFailureTest(PopupTestCase):
    """The popup failing after it started (its binary exiting: crashed, killed or ended early; its pipe full or gone):
    the chord ends, failed, and kitty's error window says so once kitty has removed the overlay, with no traceback
    prompt; nothing of the chord is left behind, and the next press starts a normal chord. Every other close of the
    overlay ends the chord with no error."""

    def setUp(self) -> None:
        super().setUp()
        self.log = self.traced(self.kitty)

    def exits_as_the_popup_shows(self) -> tuple[str, float_fakes.FakeWindow]:
        """The binary exits with the popup showing its first level, as one that crashes or ends early before drawing
        does (kitty removes its overlay either way)."""
        overlay = self.shown().window(OVERLAY_ID)
        self.kitty.popup_binary_exits()
        return EXITED, overlay

    def exits_after_a_level_change(self) -> tuple[str, float_fakes.FakeWindow]:
        overlay = self.shown().window(OVERLAY_ID)
        self.kitty.type("g")
        self.kitty.popup_binary_exits()
        return EXITED, overlay

    def gone_as_a_level_is_sent(self) -> tuple[str, float_fakes.FakeWindow]:
        """The binary has gone, its overlay not yet removed by kitty, as the next level is sent."""
        overlay = self.shown().window(OVERLAY_ID)
        self.kitty.no_fork.close_binary_ends()
        self.kitty.type("g")
        self.kitty.close_marked()
        return EXITED, overlay

    def pipe_full_as_a_level_is_sent(self) -> tuple[str, float_fakes.FakeWindow]:
        """The binary stopped reading, its pipe full, as the next level is sent: the launcher does not wait."""
        overlay, _ = self.level_change_into_a_full_pipe()
        self.kitty.close_marked()
        return PIPE_FULL, overlay

    def pipe_full_then_the_binary_refuses_and_exits(self) -> tuple[str, float_fakes.FakeWindow]:
        """The pipe full as a level is sent, then, before kitty's next pass, the binary refuses the level cut short and
        exits (continued, or killed), so kitty removes the overlay as its program exits: the full pipe was the chord's
        first failure, and is its only error."""
        overlay, _ = self.level_change_into_a_full_pipe()
        overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)
        self.kitty.popup_binary_exits()
        return PIPE_FULL, overlay

    def refused_then_exits(self) -> tuple[str, float_fakes.FakeWindow]:
        """The binary refuses a level, then exits: kitty removes the overlay before its next pass."""
        overlay = self.shown().window(OVERLAY_ID)
        overlay.set_user_var(REPORT_VAR, REFUSED_MALFORMED)
        self.kitty.popup_binary_exits()
        return MALFORMED, overlay

    def failures(self) -> dict[str, Callable[[], tuple[str, float_fakes.FakeWindow]]]:
        """Each failure injected, from a press to kitty's next pass after it: what kitty's error window says, and the
        popup's overlay."""
        return {
            "the binary exiting as the popup shows": self.exits_as_the_popup_shows,
            "the binary exiting after a level change": self.exits_after_a_level_change,
            "a level sent to a binary that has gone": self.gone_as_a_level_is_sent,
            "a level the full pipe cannot take": self.pipe_full_as_a_level_is_sent,
            "a full pipe, then the binary refusing and exiting": self.pipe_full_then_the_binary_refuses_and_exits,
            "a refusal, then the binary exiting": self.refused_then_exits,
        }

    def test_each_failure_ends_the_chord_failed_shows_one_error_and_leaves_no_fd_timer_or_callback_behind(self) -> None:
        kitty = self.kitty
        kitty.target.watchers.on_close.append(global_close_watcher)
        before = hooks(kitty.target)
        for _ in range(ROUNDS):
            for label, fail in self.failures().items():
                with self.subTest(failure=label):
                    fds, errors, lines = self.open_fds(), len(kitty.boss.errors), len(lines_of(self.log))

                    says, overlay = fail()

                    ((title, shown),) = kitty.boss.errors[errors:]
                    self.assertEqual((title, kitty.boss.handling[errors:]), (ERROR_TITLE, [None]), "traceback prompt")
                    self.assertIn(says, shown)
                    self.assertIn(str(self.binary), shown)
                    self.assertNotIn(OVERLAY_ID, kitty.boss.window_id_map, "the popup stayed open")
                    self.assertEqual(kitty.stack, [])
                    self.assertEqual((hooks(kitty.target), hooks(overlay)), (before, ([], [])))
                    self.assertEqual(hooks(kitty.window(OTHER_ID)), ([], []))
                    self.assertEqual(kitty.timers.running, {}, "the wait's timer left running")
                    self.assertEqual((kitty.floats.ticks.pending, kitty.boss.closing), ([], []), "a callback left")
                    self.assertEqual([line["end"] for line in lines_of(self.log)[lines:]], ["failed"])
                    kitty.no_fork.close_binary_ends()
                    self.assertEqual(self.open_fds(), fds, "an fd left open")

                    kitty.press()  # the next press starts a normal chord, its popup showing on a pause
                    kitty.timers.expire()
                    self.assertEqual(len(kitty.no_fork.binary_ends), 1, "no popup opened")
                    kitty.type("z")
                    kitty.close_marked()
                    self.assertEqual(kitty.boss.ran[-1], ("close_window", kitty.target))
                    self.assertEqual(lines_of(self.log)[-1]["end"], "ran")
                    self.assertEqual(len(kitty.boss.errors), errors + 1)
                    kitty.no_fork.close_binary_ends()

    def test_each_other_close_of_the_overlay_while_hooked_ends_the_chord_cancelled_with_no_error(self) -> None:
        closes: dict[str, Callable[[Kitty], None]] = {
            "its tab closing, the overlay destroyed first": Kitty.close_tab,
            "its OS window closing": Kitty.close_os_window,
            "the Target window closing": lambda kitty: kitty.close_window(TARGET_ID),
        }
        for label, close in closes.items():
            with self.subTest(close=label):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                self.log = self.traced(self.kitty)
                kitty = self.shown()
                overlay = kitty.window(OVERLAY_ID)

                close(kitty)
                if OVERLAY_ID in kitty.boss.window_id_map:  # the binary read end-of-file and exits
                    kitty.popup_binary_exits()
                kitty.floats.tick()

                self.assertEqual((kitty.boss.errors, kitty.stack, hooks(overlay)), ([], [], ([], [])))
                self.assertEqual([line["end"] for line in lines_of(self.log)], ["cancelled"])

    def test_the_binary_exiting_heard_once_a_fresh_copy_of_the_launcher_loaded_ends_the_chord_failed_with_no_error(
        self,
    ) -> None:
        """kitty saw the binary exit before a key loaded a fresh copy of the launcher (a source file changed), so the
        fresh copy's close request found no window and kitty reports the overlay's removal as the program exiting to
        the old copy's hook: the old chord ends, failed, with no error, as every close a replaced copy hears does."""
        kitty = self.shown()
        overlay = kitty.window(OVERLAY_ID)
        self.assertEqual(self.binary_reads(kitty), self.root_level)

        with mock.patch.dict(sys.modules, {"leader_chord.launcher": ModuleType("leader_chord.launcher")}):
            kitty.launcher = launcher.Launcher()  # the copy kitten_loading loads afresh: it holds no chord
            kitty.type("z")  # its close request comes too late: kitty already holds the overlay's exit
            kitty.popup_binary_exits()

        self.assertEqual((kitty.boss.errors, kitty.stack, hooks(overlay)), ([], [], ([], [])))
        self.assertEqual(self.binary_reads(kitty), b"", "the old chord's pipe left open")
        self.assertEqual((kitty.timers.running, kitty.floats.ticks.pending), ({}, []))
        self.assertEqual([line["end"] for line in lines_of(self.log)], ["failed"])

    def test_the_binary_exiting_after_the_launcher_ended_its_chord_shows_nothing(self) -> None:
        for label, end in _ENDINGS_SHOWN.items():
            if end is Kitty.popup_binary_exits:
                continue
            with self.subTest(ending=label):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                self.kitty.boss.mappings.map("ctrl+t", "new_tab")
                kitty = self.shown()

                _ = end(kitty)
                if OVERLAY_ID in kitty.boss.window_id_map:  # the binary read end-of-file and exits
                    kitty.popup_binary_exits()
                kitty.floats.tick()

                self.assertEqual(kitty.boss.errors, [])


class SourceChangeWithPopupTest(PopupTestCase):
    """A launcher source file changing while the popup shows: the chord's state is lost with the old copy of the
    launcher, so the next key or kitty shortcut, reaching a copy loaded afresh, cancels the chord and closes the popup,
    with no error and nothing left behind."""

    def test_the_next_key_or_kitty_shortcut_closes_the_popup_and_ends_the_chord_with_no_error(self) -> None:
        for key, ran in (("z", []), ("ctrl+t", [("new_tab", TARGET_ID)])):
            with self.subTest(key=key):
                self.kitty = self.installed(Kitty(MemoryChords(self.chords)))
                kitty = self.kitty
                kitty.boss.mappings.map("ctrl+t", "new_tab")
                before, fds = hooks(kitty.target), self.open_fds()
                overlay = self.shown().window(OVERLAY_ID)
                self.assertEqual(self.binary_reads(kitty), self.root_level)

                with mock.patch.dict(sys.modules, {"leader_chord.launcher": ModuleType("leader_chord.launcher")}):
                    kitty.launcher = launcher.Launcher()  # the copy kitten_loading loads afresh: it holds no chord
                    kitty.type(key)
                    self.assertEqual((kitty.stack, kitty.boss.closing), ([], [overlay]))
                    kitty.close_marked()

                self.assertEqual(self.binary_reads(kitty), b"", "the old copy's pipe left open")
                self.assertNotIn(OVERLAY_ID, kitty.boss.window_id_map)
                self.assertEqual((hooks(kitty.target), hooks(overlay)), (before, ([], [])))
                self.assertEqual((kitty.timers.running, kitty.floats.ticks.pending), ({}, []))
                self.assertEqual(kitty.boss.errors, [])
                self.assertEqual([(action, window.id if window else None) for action, window in kitty.boss.ran], ran)
                kitty.no_fork.close_binary_ends()
                self.assertEqual(self.open_fds(), fds)
                kitty.type("x")
                self.assertEqual(kitty.program, ["x"])
                kitty.press()
                kitty.type("z")
                self.assertEqual(kitty.boss.ran[-1], ("close_window", kitty.target))


if __name__ == "__main__":
    unittest.main()

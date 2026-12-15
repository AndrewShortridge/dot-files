#!/usr/bin/env python3
# Unit tests for the popup's terminal behaviour (kittens/which_key.py
# _popup_types): losing focus cancels the chord, what it writes around a
# size request to the float host, and the run request a leaf writes.
#
# kitty's tui modules import only inside kitty, and the repo's own `kittens`
# package shadows kitty's here, so the popup's classes are built on stand-ins
# that copy the parts of kitty 0.51's tui it uses: escape helpers from
# kittens/tui/operations.py, Handler.write / quit_loop / atomic_update from
# kittens/tui/handler.py, and a Loop whose _on_csi gets every CSI body.
import base64
import contextlib
import enum
import importlib
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

_REPO = os.path.join(os.path.dirname(__file__), "..", "..", "..")
sys.path.insert(0, _REPO)

# Keep the trie cache, the path and which_key's top-level sibling imports out
# of the user's cache and the other suites.
with (
    tempfile.TemporaryDirectory() as _cache,
    mock.patch.dict(os.environ, {"XDG_CACHE_HOME": _cache}),
    mock.patch.dict(sys.modules),
    mock.patch.object(sys, "path", list(sys.path)),
):
    wk = importlib.import_module("kittens.which_key")
    from kitty_float.protocol import AREA_ENV, RUN_VAR, BoxSize, request, run_request


class Mode(enum.Enum):
    FOCUS_TRACKING = 1004, "?"
    PENDING_UPDATE = 2026, "?"


def set_mode(which):
    num, private = which.value
    return f"\x1b[{private}{num}h"


def reset_mode(which):
    num, private = which.value
    return f"\x1b[{private}{num}l"


CLEAR = "\x1b[H\x1b[2J"
SYNC_START = set_mode(Mode.PENDING_UPDATE)
SYNC_END = reset_mode(Mode.PENDING_UPDATE)
FOCUS_TRACKING_ON = set_mode(Mode.FOCUS_TRACKING)


class ScreenSize:
    def __init__(self, size):
        self.rows, self.cols = size.lines, size.columns


class Timers:
    def call_later(self, delay, callback):
        return mock.Mock()


class Handler:
    def __init__(self):
        self.output = []
        self.quit_code = None
        self.screen_size = ScreenSize(BoxSize(80, 24))
        self.asyncio_loop = Timers()

    def write(self, data):
        self.output.append(data)

    def quit_loop(self, code):
        self.quit_code = code

    def on_resize(self, new_size):
        self.screen_size = new_size

    @classmethod
    def atomic_update(cls, func):
        def update(self, *args):
            self.write(SYNC_START)
            try:
                return func(self, *args)
            finally:
                self.write(SYNC_END)

        return update


class Loop:
    def __init__(self):
        self.handler = None
        self.kitty_got = []

    def _on_csi(self, csi):
        self.kitty_got.append(csi)


def _tui_modules():
    operations = types.SimpleNamespace(
        Mode=Mode,
        set_mode=set_mode,
        clear_screen=lambda: CLEAR,
        set_cursor_visible=lambda visible: "\x1b[?25h" if visible else "\x1b[?25l",
        set_cursor_position=lambda x=0, y=0: f"\x1b[{y + 1};{x + 1}H",
    )
    return {
        "kittens.tui": types.SimpleNamespace(),
        "kittens.tui.operations": operations,
        "kittens.tui.handler": types.SimpleNamespace(Handler=Handler),
        "kittens.tui.loop": types.SimpleNamespace(Loop=Loop),
    }


AREA = BoxSize(100, 30)


class PopupTest(unittest.TestCase):
    def setUp(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(sys.modules, _tui_modules()))
            stack.enter_context(mock.patch.dict(os.environ, {AREA_ENV: f"{AREA.columns}x{AREA.lines}"}))
            self.loop_type, driver_type = wk._popup_types()
            self.popup = driver_type()
        self.loop = self.loop_type()
        self.loop.handler = self.popup

    def show(self):
        """The popup past its deadline: the root level asked for, the host not yet resized."""
        self.popup._shown = True
        self.popup._show_level()
        return self.popup._requested

    def test_initialize_turns_focus_reports_on(self):
        with (
            mock.patch.object(self.popup, "_start_count_query"),
            mock.patch.object(wk, "_process_age_s", return_value=None),
        ):
            self.popup.initialize()
        self.assertIn(FOCUS_TRACKING_ON, "".join(self.popup.output))

    def test_losing_focus_cancels_the_chord(self):
        self.show()
        self.loop._on_csi(wk.FOCUS_OUT)
        self.assertEqual(self.popup.quit_code, 0)
        self.assertNotIn(RUN_VAR, "".join(self.popup.output))
        self.assertEqual(self.loop.kitty_got, [])

    def test_losing_focus_before_the_deadline_cancels_too(self):
        self.loop._on_csi(wk.FOCUS_OUT)
        self.assertEqual(self.popup.quit_code, 0)

    def test_other_reports_still_reach_kitty(self):
        for csi in ("I", "A", "27u"):
            self.loop._on_csi(csi)
        self.assertEqual(self.loop.kitty_got, ["I", "A", "27u"])
        self.assertIsNone(self.popup.quit_code)

    def test_a_size_request_clears_the_screen_in_the_same_write(self):
        requested = self.show()
        self.assertNotEqual(requested, BoxSize(80, 24))
        self.assertEqual(self.popup.output, [CLEAR + request(requested)])

    def test_every_level_change_clears_before_its_request(self):
        self.show()
        self.popup.output.clear()
        self.popup._apply("g")
        self.assertEqual(self.popup.output, [CLEAR + request(self.popup._requested)])

    def test_the_resize_draws_the_box_as_one_synchronized_update(self):
        requested = self.show()
        self.popup.output.clear()
        self.popup.on_resize(ScreenSize(requested))
        out = self.popup.output
        self.assertEqual((out[0], out[-1]), (SYNC_START, SYNC_END))
        body = "".join(out[1:-1])
        self.assertTrue(body.startswith(CLEAR))
        self.assertIn("\x1b[1;1H", body)  # the box fills the resized screen from its top-left cell
        self.assertIn("which-key", body)

    def test_a_leaf_before_the_deadline_asks_for_its_action_unseen_and_quits(self):
        self.popup._apply("c")
        self.assertEqual(self.popup.output, [run_request("close_window")])
        self.assertEqual(self.popup.quit_code, 0)

    def test_a_leaf_in_the_box_asks_for_its_action_and_quits(self):
        self.show()
        self.popup._apply("g")
        self.popup.output.clear()
        self.popup._apply("s")
        (written,) = self.popup.output
        payload = written.removeprefix(f"\x1b]1337;SetUserVar={RUN_VAR}=").removesuffix("\x07")
        action = base64.b64decode(payload).decode()
        self.assertTrue(action.endswith(" save-recipe"), action)
        self.assertEqual(written, run_request(action))
        self.assertEqual(self.popup.quit_code, 0)

    def test_cancelling_asks_for_no_action(self):
        for cancel in (lambda: self.popup._apply(wk.KEY_ESC), lambda: self.loop._on_csi(wk.FOCUS_OUT)):
            with self.subTest(cancel=cancel):
                self.setUp()
                self.show()
                cancel()
                self.assertEqual(self.popup.quit_code, 0)
                self.assertNotIn(RUN_VAR, "".join(self.popup.output))


if __name__ == "__main__":
    unittest.main()

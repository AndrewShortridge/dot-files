"""Live float tests: a program floated over a tab in a private kitty, as the ctrl+space map runs it.

Each test builds a tab whose panes (and dock, standing in for the Sidebar)
count the resizes (SIGWINCH) they get, then runs the float kitten over the
first pane. The compositor re-tiles the private kitty as windows open and
close, which resizes every pane: each float runs as a step from settled
baselines, retried once if the OS window was resized meanwhile
(live_testing.retry_on_compositor_resize). Most float float_stub.py, which asks for box sizes on keys (`1`
30x8, `2` 50x12, `3` more than fits, `q` quits); one floats the real which-key
popup. float_probe.py reads, in kitty's process, what remote control cannot:
layout visibility, the box shown, the border rects kitty sends, the tab area
and the installed patches. Runs only with WHICH_KEY_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from itertools import count
from pathlib import Path
from typing import Final, cast
from unittest import mock

from float_probe import OverlayState, Probe
from float_stub import QUIT, SIZES
from kitty_float.geometry import CellSize, Rect, largest_box
from kitty_float.host import MARGIN_CELLS
from kitty_float.protocol import BoxSize, value
from kitty_remote.live_testing import (
    QUIET_S,
    REPO,
    WHICH_KEY,
    KittyInstance,
    LiveKittyTestCase,
    real_conf_line,
    retry_on_compositor_resize,
    settled,
    skip_unless_live,
    wait_until,
)
from which_key_live import checkout_conf_line, which_key_with_chord

FLOAT_KITTEN: Final = REPO / "scripts" / "which_key_float.py"
HERE: Final = Path(__file__).resolve().parent
STUB: Final = HERE / "float_stub.py"
PROBE: Final = HERE / "float_probe.py"
COUNTER: Final = HERE / "winch_counter.py"
REAL_OPTIONS: Final = (
    "enabled_layouts",
    "window_border_width",
    "draw_minimal_borders",
    "window_border_radius",
    "window_margin_width",
    "window_padding_width",
)
"""The user's layout and border settings, so the float meets the splits and rounded borders it meets at home."""
TOO_BIG: Final = "3"
DOCK: Final = ("--type=os-window-dock", "--dock-edge=left", "--dock-size=24")
"""A dock at the left of the OS window, as the Sidebar is."""
VSPLIT: Final = "--location=vsplit"
HSPLIT: Final = "--location=hsplit"


@skip_unless_live("WHICH_KEY_LIVE")
class LiveFloatTestCase(LiveKittyTestCase):
    """A private kitty with the user's layout settings; `open_tab` builds the tab the float opens over."""

    kitty: KittyInstance
    panes: list[int]
    """The tab's panes, the float's first."""

    def setUp(self) -> None:
        conf = [real_conf_line(option) for option in REAL_OPTIONS]
        self.kitty = self.enterContext(KittyInstance.private(conf, prefix="float-live-"))
        self.scratch = self.kitty.config_dir
        self.counters: list[Path] = []
        self.panes = []
        self.stub_runs = count()
        self.stub_log = self.scratch / "stub.log"

    # -- the tab --------------------------------------------------------------------------------------------------

    def open_tab(self, *splits: str, dock: bool = False) -> None:
        """A new tab of panes (one, then one per split), with a dock if asked, the first pane focused."""
        self.panes = [self.counting_window("--type=tab"), *(self.counting_window(split) for split in splits)]
        if dock:
            self.counting_window(*DOCK)
        self.kitty.focus_os_window()
        self.kitty.focus_window(self.panes[0])
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == self.panes[0]), "the pane never got focus")

    def counting_window(self, *launch: str) -> int:
        """A window launched with `launch` options, counting its resizes; its id."""
        count_file = self.scratch / f"resizes-{len(self.counters)}"
        before = self.kitty.window_ids()
        self.kitty.action("launch", *launch, sys.executable, str(COUNTER), str(count_file))
        window = self.kitty.opened_since(before)
        assert window is not None, f"`launch {' '.join(launch)}` opened no window"
        self.assertTrue(wait_until(count_file.exists), f"window {window} never counted")
        self.counters.append(count_file)
        return window

    def resizes(self) -> list[str]:
        return [count_file.read_text() for count_file in self.counters]

    def pane_sizes(self) -> list[tuple[int, int]]:
        return [self.kitty.size(pane) for pane in self.panes]

    def take_baselines(self) -> None:
        """The resize counts, pane sizes and border rects the float must leave as they are, from now."""
        self.resizes_before = settled(self.resizes, QUIET_S)
        self.sizes_before = self.pane_sizes()
        self.borders_before = self.probe(0)["borders"]

    # -- the float ------------------------------------------------------------------------------------------------

    def floating(self, step: Callable[[int], None], *, opens: Callable[[], int] | None = None) -> None:
        """Run `step` on a float opened (by `opens`, default the stub) from fresh baselines; once more if the
        compositor resized kitty during a failing try. The float is closed after each try."""

        def attempt() -> None:
            self.take_baselines()
            overlay = (opens or self.open_float)()
            try:
                step(overlay)
            finally:
                if overlay in self.kitty.window_ids():
                    self.kitty.close_window(overlay)
                    wait_until(lambda: overlay not in self.kitty.window_ids())

        retry_on_compositor_resize(self.kitty, attempt)

    def open_float(self) -> int:
        """Run the float kitten as the ctrl+space map does, with the stub; the overlay's id once the stub runs."""
        self.stub_log = self.scratch / f"stub-{next(self.stub_runs)}.log"
        before = self.kitty.window_ids()
        self.kitty.action("kitten", str(FLOAT_KITTEN), sys.executable, str(STUB), str(self.stub_log))
        overlay = self.kitty.opened_since(before)
        assert overlay is not None, "the float kitten opened no overlay"
        self.assertTrue(wait_until(lambda: self.stub_log.exists() and "size" in self.stub_log.read_text()))
        return overlay

    def stub_sizes(self) -> list[tuple[int, int]]:
        lines = self.stub_log.read_text().splitlines()
        return [
            (int(cols), int(rows)) for _, cols, rows in (line.split() for line in lines if line.startswith("size "))
        ]

    def probe(self, overlay: int) -> Probe:
        """The float over the first pane as kitty sees it; `overlay` 0 before one opens."""
        out = self.scratch / "probe.json"
        out.unlink(missing_ok=True)
        self.kitty.action("kitten", str(PROBE), str(out), str(overlay), str(self.panes[0]))
        self.assertTrue(wait_until(out.exists), "the probe kitten never ran")
        return cast("Probe", json.loads(out.read_text()))

    def overlay_state(self, overlay: int) -> OverlayState:
        state = self.probe(overlay)["overlay"]
        assert state is not None, "the overlay is gone"
        return state

    def request(self, overlay: int, key: str, expected: BoxSize) -> None:
        """Press `key` in the stub and wait until the overlay is the `expected` box."""
        self.kitty.press(key, overlay)
        cells = (expected.columns, expected.lines)
        self.assertTrue(
            wait_until(lambda: self.kitty.size(overlay) == cells), f"overlay {self.kitty.size(overlay)} != {cells}"
        )
        self.assertTrue(wait_until(lambda: self.stub_sizes()[-1] == cells), f"the stub saw {self.stub_sizes()}")

    def close(self, overlay: int) -> Probe:
        """Quit the stub; the probe once the overlay is gone."""
        self.kitty.press(QUIT, overlay)
        self.assertTrue(wait_until(lambda: overlay not in self.kitty.window_ids()), "the overlay stayed open")
        return self.probe(overlay)

    # -- assertions -----------------------------------------------------------------------------------------------

    def assertHidden(self, probe: Probe) -> None:
        """The overlay shows nothing, the pane under it shows as before, and the borders are kitty's as before."""
        self.assertEqual(probe["overlay"], {"visible": True, "screen": list(self.sizes_before[0]), "box": None})
        self.assertTrue(probe["pane_visible"])
        self.assertEqual(probe["borders"], self.borders_before)

    def assertAnchoredBottomRight(self, probe: Probe, size: BoxSize) -> None:
        overlay = probe["overlay"]
        assert overlay is not None and overlay["box"] is not None, f"no box: {probe}"
        area, (cell_width, cell_height) = Rect(*probe["area"]), probe["cell"]
        right, bottom = area.right - MARGIN_CELLS * cell_width, area.bottom - MARGIN_CELLS * cell_height
        box = [right - size.columns * cell_width, bottom - size.lines * cell_height, right, bottom]
        self.assertEqual(overlay["box"], box)
        self.assertEqual(overlay["screen"], [size.columns, size.lines])
        self.assertTrue(probe["pane_visible"])

    def assertRestored(self, probe: Probe) -> None:
        self.assertIsNone(probe["overlay"])
        self.assertEqual(probe["patched"], [])
        self.assertTrue(probe["borders_restored"])
        self.assertTrue(probe["pane_visible"])
        self.assertEqual(probe["borders"], self.borders_before)

    def assertNoPaneResized(self) -> None:
        self.assertEqual(settled(self.resizes, QUIET_S), self.resizes_before, "a window got SIGWINCH")
        self.assertEqual(self.pane_sizes(), self.sizes_before)


class ThreeSplitTest(LiveFloatTestCase):
    """The float over the left pane of a tab split in three (left; top-right; bottom-right)."""

    def setUp(self) -> None:
        super().setUp()
        self.open_tab(VSPLIT, HSPLIT)

    def test_hidden_until_the_first_request_then_the_requested_box_with_no_pane_resized(self) -> None:
        self.floating(self.hidden_then_each_request)

    def hidden_then_each_request(self, overlay: int) -> None:
        time.sleep(QUIET_S)
        hidden = self.probe(overlay)
        self.assertHidden(hidden)
        self.assertEqual(self.kitty.size(overlay), self.sizes_before[0])
        largest = _largest(hidden)
        self.assertIn(f"area {value(largest)}", self.stub_log.read_text().splitlines())
        self.assertNoPaneResized()

        for key in ("1", "2"):
            self.request(overlay, key, SIZES[key])
            self.assertAnchoredBottomRight(self.probe(overlay), SIZES[key])
            self.assertNoPaneResized()

        self.request(overlay, TOO_BIG, largest)
        self.assertAnchoredBottomRight(self.probe(overlay), largest)
        self.assertNoPaneResized()

    def test_resizing_the_kitty_window_keeps_the_box_anchored_and_clamped(self) -> None:
        self.kitty.settle()
        overlay = self.open_float()
        largest = _largest(self.probe(overlay))
        self.request(overlay, TOO_BIG, largest)
        area_before = self.probe(overlay)["area"]

        # Tiling compositors (COSMIC here) refuse to resize a tiled window to a given size, but all of them maximize.
        self.kitty.client.call(self.kitty.address, "resize-os-window", {"action": "toggle-maximized"})
        self.assertTrue(
            wait_until(lambda: self.probe(overlay)["area"] != area_before, timeout_s=5),
            "the compositor never resized the kitty window",
        )
        probe = settled(lambda: self.probe(overlay), QUIET_S)
        resized = _largest(probe)
        self.assertNotEqual(resized, largest)
        self.assertEqual(self.kitty.size(overlay), (resized.columns, resized.lines))
        self.assertAnchoredBottomRight(probe, resized)

    def test_closing_restores_the_layout_borders_and_focus(self) -> None:
        def show_then_close(overlay: int) -> None:
            self.request(overlay, "1", SIZES["1"])
            self.assertRestored(self.close(overlay))
            self.assertTrue(wait_until(lambda: self.kitty.active_window() == self.panes[0]), "focus did not return")
            self.assertNoPaneResized()

        self.floating(show_then_close)
        self.assertLogClean(self.kitty)

    def test_the_leader_again_closes_the_float_instead_of_opening_another(self) -> None:
        def leader_again(overlay: int) -> None:
            before = self.kitty.window_ids()
            self.kitty.action("kitten", str(FLOAT_KITTEN), sys.executable, str(STUB), str(self.stub_log))
            self.assertTrue(wait_until(lambda: overlay not in self.kitty.window_ids()), "the open float stayed")
            self.assertEqual(self.kitty.window_ids(), before - {overlay})
            self.assertRestored(self.probe(overlay))

        self.floating(leader_again)
        self.assertLogClean(self.kitty)


class HiddenFloatTest(LiveFloatTestCase):
    """While the float waits for its program's first request, nothing in the tab changes."""

    def test_a_lone_pane_beside_a_dock_keeps_its_size_and_outline(self) -> None:
        def hidden_shown_closed(overlay: int) -> None:
            time.sleep(QUIET_S)
            self.assertHidden(self.probe(overlay))
            self.assertNoPaneResized()
            self.request(overlay, "1", SIZES["1"])
            self.assertNoPaneResized()
            self.assertRestored(self.close(overlay))
            self.assertNoPaneResized()

        self.open_tab(dock=True)
        self.floating(hidden_shown_closed)

    def test_two_panes_keep_their_outlines(self) -> None:
        def hidden(overlay: int) -> None:
            time.sleep(QUIET_S)
            self.assertHidden(self.probe(overlay))
            self.assertNoPaneResized()

        self.open_tab(VSPLIT)
        self.floating(hidden)


class FastChordTest(LiveFloatTestCase):
    """A chord typed before the which-key popup's delay dispatches without the box ever showing."""

    def setUp(self) -> None:
        self.which_key_log = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="float-live-"))) / "which_key"
        self.enterContext(mock.patch.dict(os.environ, {"WK_TEST_LOG": str(self.which_key_log)}))
        super().setUp()
        self.open_tab(VSPLIT)

    def test_a_fast_chord_dispatches_with_no_box_and_no_pane_resized(self) -> None:
        marker = self.scratch / "chord-ran"
        chord_kitten = self.scratch / "chord_kitten.py"
        chord_kitten.write_text(
            "def main(args):\n    pass\n\n\n"
            "def handle_result(args, answer, target_window_id, boss):\n"
            f"    __import__('pathlib').Path({str(marker)!r}).touch()\n\n\n"
            "handle_result.no_ui = True\n"
        )
        which_key = which_key_with_chord(self.kitty, "z", f"kitten {chord_kitten}")

        def open_popup_and_type_the_chord() -> int:
            marker.unlink(missing_ok=True)
            self.which_key_log.unlink(missing_ok=True)
            name, *args = checkout_conf_line("map ctrl+space").split()[2:]
            before = self.kitty.window_ids()
            self.kitty.action(name, *(str(which_key) if arg == str(WHICH_KEY) else arg for arg in args))
            popup = self.kitty.opened_since(before)
            assert popup is not None, "the which-key popup never opened"
            self.kitty.press("z", popup)
            return popup

        def dispatched_unseen(popup: int) -> None:
            self.assertTrue(wait_until(marker.exists, timeout_s=5), "the chord never ran")
            self.assertTrue(wait_until(lambda: popup not in self.kitty.window_ids()), "the popup stayed open")
            self.assertNotIn("t_draw", self.which_key_log.read_text())
            self.assertRestored(self.probe(popup))
            self.assertNoPaneResized()

        self.floating(dispatched_unseen, opens=open_popup_and_type_the_chord)
        self.assertLogClean(self.kitty)


def _largest(probe: Probe) -> BoxSize:
    """The largest box the probed tab area holds."""
    return largest_box(Rect(*probe["area"]), CellSize(*probe["cell"]), MARGIN_CELLS)


if __name__ == "__main__":
    unittest.main()

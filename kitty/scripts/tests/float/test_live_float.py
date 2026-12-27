"""Live float tests: a program floated over a tab in a private kitty by the float host (kitty_float.host).

Each test builds a tab whose panes (and dock, standing in for the Sidebar)
count the resizes (SIGWINCH) they get, then runs stub_float_kitten.py over the
first pane, which floats float_stub.py through the float host as the Which-key
popup's launcher floats its binary (open_float: hidden until its program asks
for a box); the stub asks for box sizes on keys (`1` 30x8,
`2` 50x12, `3` more than fits, `q` quits). The compositor re-tiles the private
kitty as windows open and close, which resizes every pane: each float runs as
a step from settled baselines, retried once if the OS window was resized
meanwhile (live_testing.retry_on_compositor_resize). float_probe.py reads, in
kitty's process, what remote control cannot: layout visibility, the box shown,
the border rects kitty sends, the tab area and the installed patches. Runs only
with WHICH_KEY_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import sys
import time
import unittest
from collections.abc import Callable
from itertools import count
from pathlib import Path
from typing import Final

from float_probe import OverlayState, Probe
from float_stub import QUIT, SIZES
from kitty_float.protocol import BoxSize, value
from kitty_remote.live_testing import (
    QUIET_S,
    KittyInstance,
    LiveKittyTestCase,
    real_conf_line,
    retry_on_compositor_resize,
    settled,
    skip_unless_live,
    wait_until,
)
from which_key_live import bottom_right_box, largest_box_of, run_probe

HERE: Final = Path(__file__).resolve().parent
STUB_FLOAT_KITTEN: Final = HERE / "stub_float_kitten.py"
STUB: Final = HERE / "float_stub.py"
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

    def floating(self, step: Callable[[int], None]) -> None:
        """Run `step` on the stub's float, opened from fresh baselines; once more if the compositor resized kitty
        during a failing try. The float is closed after each try."""

        def attempt() -> None:
            self.take_baselines()
            overlay = self.open_float()
            try:
                step(overlay)
            finally:
                if overlay in self.kitty.window_ids():
                    self.kitty.close_window(overlay)
                    wait_until(lambda: overlay not in self.kitty.window_ids())

        retry_on_compositor_resize(self.kitty, attempt)

    def open_float(self) -> int:
        """Float the stub over the focused pane (STUB_FLOAT_KITTEN); the overlay's id once the stub runs."""
        self.stub_log = self.scratch / f"stub-{next(self.stub_runs)}.log"
        before = self.kitty.window_ids()
        self.kitty.action("kitten", str(STUB_FLOAT_KITTEN), sys.executable, str(STUB), str(self.stub_log))
        overlay = self.kitty.opened_since(before)
        assert overlay is not None, "the float host opened no overlay"
        self.assertTrue(wait_until(lambda: self.stub_log.exists() and "size" in self.stub_log.read_text()))
        return overlay

    def stub_sizes(self) -> list[tuple[int, int]]:
        lines = self.stub_log.read_text().splitlines()
        return [
            (int(cols), int(rows)) for _, cols, rows in (line.split() for line in lines if line.startswith("size "))
        ]

    def probe(self, overlay: int) -> Probe:
        """The float over the first pane as kitty sees it; `overlay` 0 before one opens."""
        return run_probe(self.kitty, self.scratch / "probe.json", overlay, self.panes[0])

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
        self.assertEqual(overlay["box"], bottom_right_box(probe, size))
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
        largest = largest_box_of(hidden)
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
        largest = largest_box_of(self.probe(overlay))
        self.request(overlay, TOO_BIG, largest)
        area_before = self.probe(overlay)["area"]

        # Tiling compositors (COSMIC here) refuse to resize a tiled window to a given size, but all of them maximize.
        self.kitty.client.call(self.kitty.address, "resize-os-window", {"action": "toggle-maximized"})
        self.assertTrue(
            wait_until(lambda: self.probe(overlay)["area"] != area_before, timeout_s=5),
            "the compositor never resized the kitty window",
        )
        probe = settled(lambda: self.probe(overlay), QUIET_S)
        resized = largest_box_of(probe)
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

    def test_the_same_float_again_closes_it_instead_of_opening_another(self) -> None:
        def again(overlay: int) -> None:
            before = self.kitty.window_ids()
            self.kitty.action("kitten", str(STUB_FLOAT_KITTEN), sys.executable, str(STUB), str(self.stub_log))
            self.assertTrue(wait_until(lambda: overlay not in self.kitty.window_ids()), "the open float stayed")
            self.assertEqual(self.kitty.window_ids(), before - {overlay})
            self.assertRestored(self.probe(overlay))

        self.floating(again)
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


if __name__ == "__main__":
    unittest.main()

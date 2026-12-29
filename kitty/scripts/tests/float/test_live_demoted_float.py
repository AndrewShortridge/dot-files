"""Live probe: a float demoted in one call hands its Target window back at once (ADR-0008), in a private kitty.

Pins the kitty 0.51.1 internals ADR-0008 relies on, so a kitty upgrade that breaks one fails the test named for it.
Each test floats float_stub.py over a Target window running the key recorder the way the Float host does
(stub_float_kitten.py: kitty_float.host's claim and open_float; the overlay's background magenta, its box 30x8),
then hands kitty, in one turn of its main loop, DEMOTE_KITTEN, which demotes the float in one call through the Float
host's entry point, kitty_float.host.hand_back: it undoes the Float host's patches (the tab carries no float mark, the
Target window takes its own layout visibility again), moves the Target window back to the top of its window group
(Boss.set_active_window), then marks the overlay for close. In that order: moved first, with the patches still on,
kitty's layout sets the Target window's visibility through the Float host's patches, which leave it undrawn until
kitty removes the overlay. The kitten logs, as JSON lines, kitty's state just before and just after the demotion,
every focus change that reaches a window, the first frame kitty draws after it, and kitty's state as it removes the
overlay. Runs only with WHICH_KEY_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import json
import os
import unittest
from itertools import count
from pathlib import Path
from typing import Final, cast

from float_stub import SIZES
from kitty_remote.live_testing import (
    QUIET_S,
    Action,
    KeyPress,
    KeysHandled,
    KittyInstance,
    Step,
    poll,
    real_conf_line,
    retry_on_compositor_resize,
    settled,
    shows,
    skip_unless_live,
    wait_until,
)
from picker_live import KITTEN as PICKER_KITTEN
from picker_live import private_session_home
from pickers.commands import TITLE as COMMAND_PALETTE
from pickers.launcher import BINARY
from which_key_live import (
    DEMOTE_KITTEN,
    DEMOTE_KITTEN_NAME,
    FOCUSED,
    HELD,
    NEXT_TURN,
    DemoteKittenRequest,
    Demotion,
    LivePanesTestCase,
    kitten_lines,
    open_stub_float,
    run_probe,
)

OVERLAY_COLOUR: Final = "--color=background=#ff00ff"
"""The overlay's launch option: the magenta DEMOTE_KITTEN counts in a frame."""
BOX_KEY: Final = "1"
"""float_stub's key asking for its 30x8 box."""


@skip_unless_live("WHICH_KEY_LIVE")
class DemotedFloatTestCase(LivePanesTestCase):
    """A private kitty with the user's layouts and, linked when installed, the Pickers' binary; a Target window
    running the key recorder, focused, beside the first window; DEMOTE_KITTEN in its config dir."""

    target: int
    received: Path
    """The file the Target window's key recorder appends what it receives to."""

    def setUp(self) -> None:
        installed = tuple(binary for binary in (BINARY,) if os.access(binary, os.X_OK))
        _ = private_session_home(self, installed)
        conf = [real_conf_line("enabled_layouts")]
        self.kitty = self.enterContext(KittyInstance.private(conf, prefix="demoted-float-live-"))
        self.scratch = self.kitty.config_dir
        self.kitten = self.scratch / DEMOTE_KITTEN_NAME
        self.kitten.write_text(DEMOTE_KITTEN)
        self.runs = count()
        self.target, self.received = self.recorder_pane()

    def float_over(self) -> int:
        """The stub floated over the Target window, its 30x8 box shown: the overlay's id."""
        overlay = open_stub_float(self.kitty, self.scratch / f"stub-{next(self.runs)}.log", OVERLAY_COLOUR)
        self.kitty.press(BOX_KEY, overlay)
        box = SIZES[BOX_KEY]
        cells = (box.columns, box.lines)
        self.assertTrue(wait_until(lambda: self.kitty.size(overlay) == cells), f"{self.kitty.size(overlay)} != {cells}")
        return overlay

    def demote(
        self, overlay: int, *after: Step, action: str | None = None, frame: bool = False
    ) -> tuple[KeysHandled, Demotion]:
        """The float over the Target window demoted (DEMOTE_KITTEN), `action` run in the demoting call, then `after`
        handed to kitty in the same turn: what handing them to kitty did, and what the kitten logged once kitty
        removed the overlay."""
        asked = DemoteKittenRequest(overlay, self.target, demote=True, action=action, frame=frame)
        out, request = asked.write(self.scratch, next(self.runs))
        handled = self.kitty.handle_keys([HELD, FOCUSED, Action(f"kitten {self.kitten} {request}"), *after])
        self.assertTrue(wait_until(lambda: overlay not in self.kitty.window_ids()), "kitty never removed the overlay")
        kinds = ("removed", "first_frame") if frame else ("removed",)
        demotion = Demotion.read(kitten_lines(self, self.kitty, out, kinds))
        self.assertEqual(
            demotion.before["group"],
            [self.target, overlay],
            "the float opened over another window than the Target window",
        )
        return handled, demotion

    def first_frame_of(self, overlay: int) -> int:
        """The overlay's magenta pixels in the next frame kitty draws, the float left as it is."""
        out, request = DemoteKittenRequest(overlay, self.target, frame=True).write(self.scratch, next(self.runs))
        self.kitty.action("kitten", str(self.kitten), str(request))
        (line,) = kitten_lines(self, self.kitty, out, ("first_frame",))
        return cast("int", json.loads(line)[1])


class DemotionTest(DemotedFloatTestCase):
    """The float over the Target window demoted, nothing run in the demoting call."""

    def test_in_the_demoting_call_the_target_window_is_kittys_active_window_and_the_window_its_group_draws(
        self,
    ) -> None:
        overlay = self.float_over()

        _, demotion = self.demote(overlay)

        before, demoted = demotion.before, demotion.demoted
        self.assertEqual((before["active"], before["drawn"]), (overlay, [overlay]), "floated, the overlay was on top")
        self.assertEqual(demoted["active"], self.target)
        self.assertEqual(demoted["group"], [overlay, self.target])
        self.assertEqual(demoted["drawn"], [self.target])
        self.assertTrue(demoted["target_visible"])
        self.assertFalse(demoted["overlay_visible"])
        self.assertEqual(demotion.focus_in_the_demoting_call(), [(overlay, False), (self.target, True)])

    def test_a_key_in_the_demoting_turn_and_one_on_the_next_turn_reach_the_target_windows_program(self) -> None:
        overlay = self.float_over()

        handled, _ = self.demote(overlay, KeyPress.typing("a"), NEXT_TURN, KeyPress.typing("b"))

        self.assertIn(overlay, handled.windows[0], "kitty removed the overlay before the key in the demoting turn")
        self.assertIn(overlay, handled.windows[1], "kitty removed the overlay before the key on the next turn")
        self.assertEqual(settled(self.received.read_bytes, QUIET_S), b"ab")

    def test_kitty_removing_the_overlay_later_changes_no_active_window_and_reaches_no_window_with_a_focus_change(
        self,
    ) -> None:
        overlay = self.float_over()

        _, demotion = self.demote(overlay)

        self.assertEqual(demotion.removal["active"], self.target)
        self.assertEqual(demotion.focus_at_removal(), [])
        self.assertEqual(self.kitty.active_window(), self.target)
        self.assertLogClean(self.kitty)

    def test_the_float_hosts_patches_undone_at_demotion_and_again_at_close_leave_the_target_window_drawn_whole_and_the_tab_unmarked(
        self,
    ) -> None:
        def demoted_and_closed() -> None:
            size = self.kitty.size(self.target)
            overlay = self.float_over()

            _, demotion = self.demote(overlay)

            before, demoted = demotion.before, demotion.demoted
            self.assertTrue(before["float_mark"] and before["pane_patched"], "the Float host had patched nothing")
            self.assertFalse(demoted["float_mark"])
            self.assertFalse(demoted["pane_patched"])
            self.assertTrue(demoted["target_visible"])
            self.assertEqual(demoted["target_size"], list(size))
            self.assertFalse(demotion.removal["float_mark"])
            probe = run_probe(self.kitty, self.scratch / "probe.json", overlay, self.target)
            self.assertIsNone(probe["overlay"])
            self.assertEqual(probe["patched"], [])
            self.assertTrue(probe["borders_restored"])
            self.assertTrue(probe["pane_visible"])
            self.assertEqual(self.kitty.size(self.target), size)

        retry_on_compositor_resize(self.kitty, demoted_and_closed)
        self.assertLogClean(self.kitty)


class ActionInTheDemotingCallTest(DemotedFloatTestCase):
    """An action run against the Target window in the demoting call, after the demotion, opens a window."""

    def test_a_new_tab_opened_in_the_demoting_call_stays_active_after_the_overlays_removal(self) -> None:
        self.assertOpenedWindowStaysActive("launch --type=tab")

    def test_a_split_opened_in_the_demoting_call_stays_active_after_the_overlays_removal(self) -> None:
        self.assertOpenedWindowStaysActive("launch --location=vsplit")

    def test_a_picker_opened_over_the_target_window_in_the_demoting_call_stays_active_after_the_overlays_removal(
        self,
    ) -> None:
        self.skip_without_the_pickers_binary()

        picker, demotion = self.assertOpenedWindowStaysActive(f"kitten {PICKER_KITTEN} commands")

        acted = demotion.acted
        assert acted is not None
        self.assertEqual(acted["group"][-1], picker, "the Picker opened over another window than the Target window")
        self.assertTrue(poll(lambda: shows(self.kitty, picker, COMMAND_PALETTE)), self.kitty.screen_text(picker))

    def assertOpenedWindowStaysActive(self, action: str) -> tuple[int, Demotion]:
        """`action`, run in the demoting call, opened a window kitty made active then, still active once kitty
        removed the overlay, with no focus change at the removal: that window's id, and what the kitten logged."""
        overlay = self.float_over()
        before = self.kitty.window_ids()

        _, demotion = self.demote(overlay, action=action)

        acted = demotion.acted
        assert acted is not None
        opened = acted["active"]
        self.assertNotIn(opened, before, f"`{action}` left an old window active")
        self.assertEqual(demotion.removal["active"], opened)
        self.assertEqual(demotion.focus_at_removal(), [])
        self.assertEqual(self.kitty.active_window(), opened)
        self.assertLogClean(self.kitty)
        return opened, demotion


class FirstFrameTest(DemotedFloatTestCase):
    """What kitty draws between the demotion and the overlay's removal."""

    def test_the_first_frame_kitty_draws_after_the_demotion_shows_none_of_the_overlay(self) -> None:
        overlay = self.float_over()
        self.assertGreater(self.first_frame_of(overlay), 0, "a frame never showed the floated overlay's magenta")

        _, demotion = self.demote(overlay, frame=True)

        self.assertEqual(demotion.first_frame, 0)
        self.assertLess(
            demotion.kinds.index("first_frame"), demotion.kinds.index("removed"), "drawn after kitty removed it"
        )


if __name__ == "__main__":
    unittest.main()

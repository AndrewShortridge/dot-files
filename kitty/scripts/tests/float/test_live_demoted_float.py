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
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Final, TypedDict, cast

from float_stub import SIZES
from kitty_float.host import FLOAT_MARK
from kitty_remote.live_testing import (
    QUIET_S,
    REPO,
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
from which_key_live import FOCUSED, HELD, NEXT_TURN, LivePanesTestCase, open_stub_float, run_probe

OVERLAY_COLOUR: Final = "--color=background=#ff00ff"
"""The overlay's launch option: the magenta DEMOTE_KITTEN counts in a frame."""
BOX_KEY: Final = "1"
"""float_stub's key asking for its 30x8 box."""
DEMOTE_KITTEN_NAME: Final = "demote_float.py"
DEMOTE_KITTEN: Final = '''\
"""No-UI kitten for test_live_demoted_float.py: demotes the float over a Target window in one call, as a closing float
does (ADR-0008, kitty_float.host.hand_back), logging what kitty does as JSON lines `[kind, payload]`.

  kitten demote_float.py REQUEST

REQUEST is a JSON file: `out` (the lines' file), `scripts` (the checkout's scripts/, where kitty_float is), `overlay`
and `target` (window ids), `float_mark` (the tab attribute naming the float, kitty_float.host.FLOAT_MARK), `demote`
(false: only log the first frame), `frame` (log how many of the overlay's magenta pixels the first frame kitty draws
next shows) and `action` (a kitty action run against the Target window after the demotion, or null)."""
import json
import sys


def main(args):
    pass


def log(out, kind, payload):
    with open(out, "a") as lines:
        lines.write(json.dumps([kind, payload]) + "\\n")


def overlay_pixels(pixels):
    """How many RGBA `pixels` are the overlay's magenta (#ff00ff)."""
    return sum(1 for r, g, b in zip(pixels[0::4], pixels[1::4], pixels[2::4]) if r > 200 and g < 60 and b > 200)


def snapshot(boss, mark, tab, overlay, target):
    group = tab.windows.group_for_window(target)
    return {
        "active": boss.active_window.id,
        "group": [window.id for window in group.windows],
        "drawn": [
            window.id for window, visible in tab.windows.iter_windows_with_visibility()
            if visible and window in group.windows
        ],
        "target_visible": target.is_visible_in_layout,
        "overlay_visible": overlay.is_visible_in_layout,
        "float_mark": mark in vars(tab),
        "pane_patched": "set_visible_in_layout" in vars(target),
        "target_size": [target.screen.columns, target.screen.lines],
    }


def hear_focus(boss, out, overlay_id, heard):
    """Log every focus change that reaches a window not yet heard (Window.actions_on_focus_change), and whether the
    overlay was still in kitty's window map then."""
    def changed(window, focused):
        log(out, "focus", {"window": window.id, "focused": focused, "overlay_open": overlay_id in boss.window_id_map})

    for window in boss.window_id_map.values():
        if window.id not in heard:
            heard.add(window.id)
            window.actions_on_focus_change.append(changed)


def handle_result(args, answer, target_window_id, boss):
    with open(args[1]) as request_file:
        request = json.load(request_file)
    out, mark = request["out"], request["float_mark"]
    overlay, target = boss.window_id_map[request["overlay"]], boss.window_id_map[request["target"]]
    tab = target.tabref()

    def first_frame(os_window_id, window_id, pixels, width, height):
        log(out, "first_frame", overlay_pixels(pixels))

    if not request["demote"]:
        boss.request_thumbnail(target.os_window_id, first_frame, no_scaling=True)
        return
    sys.path.insert(0, request["scripts"])
    try:
        from kitty_float.host import hand_back  # the copy stub_float_kitten.py loaded, which made the float
    finally:
        sys.path.remove(request["scripts"])
    heard = set()
    hear_focus(boss, out, overlay.id, heard)
    log(out, "before", snapshot(boss, mark, tab, overlay, target))
    hand_back(boss, overlay)
    log(out, "demoted", snapshot(boss, mark, tab, overlay, target))
    if request["frame"]:
        boss.request_thumbnail(target.os_window_id, first_frame, no_scaling=True)
    if request["action"]:
        boss.combine(request["action"], window_for_dispatch=target)
        hear_focus(boss, out, overlay.id, heard)
        log(out, "acted", snapshot(boss, mark, tab, overlay, target))

    def removed(window):
        log(out, "removed", {"active": boss.active_window.id, "float_mark": mark in vars(tab)})

    overlay.actions_on_removal.append(removed)


handle_result.no_ui = True
'''


class Snapshot(TypedDict):
    """kitty's state as DEMOTE_KITTEN reads it in its call."""

    active: int
    """kitty's active window (Boss.active_window): where a key goes."""
    group: list[int]
    """The Target window's window group, bottom to top."""
    drawn: list[int]
    """The windows of that group kitty's layout draws (WindowList.iter_windows_with_visibility)."""
    target_visible: bool
    """The Target window's layout flag (Window.is_visible_in_layout)."""
    overlay_visible: bool
    float_mark: bool
    """Whether the tab carries the float mark (kitty_float.host.FLOAT_MARK)."""
    pane_patched: bool
    """Whether the Float host's patch is on the Target window's set_visible_in_layout."""
    target_size: list[int]
    """The Target window's [columns, lines]."""


class FocusHeard(TypedDict):
    """A focus change that reached a window (Window.actions_on_focus_change)."""

    window: int
    focused: bool
    overlay_open: bool
    """Whether the overlay was still in kitty's window map: False once kitty removes it."""


class Removal(TypedDict):
    """kitty's state as it removes the overlay (Window.actions_on_removal), the window removed from its tab."""

    active: int
    float_mark: bool


@dataclass(frozen=True, slots=True)
class Demotion:
    """What DEMOTE_KITTEN logged, in order."""

    kinds: list[str]
    """Each line's kind, in the order logged."""
    before: Snapshot
    demoted: Snapshot
    """Just after the demotion, in the same call."""
    acted: Snapshot | None
    """Just after the action run in the demoting call; None without one."""
    focus: list[FocusHeard]
    first_frame: int | None
    """The overlay's magenta pixels in the first frame kitty drew after the demotion; None unless asked for."""
    removal: Removal

    @classmethod
    def read(cls, lines: Sequence[str]) -> Demotion:
        logged = [cast("tuple[str, object]", tuple(json.loads(line))) for line in lines]
        found = dict(logged)  # every kind but `focus` is logged at most once
        return cls(
            [kind for kind, _ in logged],
            cast("Snapshot", found["before"]),
            cast("Snapshot", found["demoted"]),
            cast("Snapshot | None", found.get("acted")),
            [cast("FocusHeard", payload) for kind, payload in logged if kind == "focus"],
            cast("int | None", found.get("first_frame")),
            cast("Removal", found["removed"]),
        )

    def focus_in_the_demoting_call(self) -> list[tuple[int, bool]]:
        """The focus changes heard between the snapshots before and just after the demotion: (window, focused)."""
        start, end = self.kinds.index("before"), self.kinds.index("demoted")
        first = self.kinds[:start].count("focus")
        heard = self.focus[first : first + self.kinds[start:end].count("focus")]
        return [(event["window"], event["focused"]) for event in heard]

    def focus_at_removal(self) -> list[FocusHeard]:
        """The focus changes that reached a window once kitty had taken the overlay out of its window map."""
        return [event for event in self.focus if not event["overlay_open"]]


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
        out, request = self.request(overlay, demote=True, action=action, frame=frame)
        handled = self.kitty.handle_keys([HELD, FOCUSED, Action(f"kitten {self.kitten} {request}"), *after])
        self.assertTrue(wait_until(lambda: overlay not in self.kitty.window_ids()), "kitty never removed the overlay")
        kinds = ("removed", "first_frame") if frame else ("removed",)
        demotion = Demotion.read(self.logged(out, kinds))
        self.assertEqual(
            demotion.before["group"],
            [self.target, overlay],
            "the float opened over another window than the Target window",
        )
        return handled, demotion

    def first_frame_of(self, overlay: int) -> int:
        """The overlay's magenta pixels in the next frame kitty draws, the float left as it is."""
        out, request = self.request(overlay, demote=False, action=None, frame=True)
        self.kitty.action("kitten", str(self.kitten), str(request))
        (line,) = self.logged(out, ("first_frame",))
        return cast("int", json.loads(line)[1])

    def request(self, overlay: int, *, demote: bool, action: str | None, frame: bool) -> tuple[Path, Path]:
        """DEMOTE_KITTEN's request file for `overlay` over the Target window, and the file it logs to."""
        run = next(self.runs)
        out, request = self.scratch / f"demotion-{run}.jsonl", self.scratch / f"demotion-{run}.json"
        fields = {
            "out": str(out),
            "scripts": str(REPO / "scripts"),
            "overlay": overlay,
            "target": self.target,
            "float_mark": FLOAT_MARK,
        }
        request.write_text(json.dumps({**fields, "demote": demote, "action": action, "frame": frame}))
        return out, request

    def logged(self, out: Path, kinds: Sequence[str]) -> list[str]:
        """DEMOTE_KITTEN's lines in `out` once it has logged each of `kinds` and nothing more for QUIET_S."""

        def complete() -> bool:
            text = out.read_text() if out.exists() else ""
            return all(f'["{kind}"' in text for kind in kinds)

        self.assertTrue(wait_until(complete), f"the kitten never logged all of {kinds}: {self.kitty.log.read_text()}")
        return settled(out.read_text, QUIET_S).splitlines()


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

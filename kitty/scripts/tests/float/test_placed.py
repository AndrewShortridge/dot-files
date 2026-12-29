"""A launcher-placed float (open_placed): shown at once at its anchor and fixed size; its program's user vars go to the launcher."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from types import FunctionType, ModuleType
from unittest import mock

from float_fakes import (
    BORDERS,
    ERROR_TITLE,
    OTHER_PANE_ID,
    OVERLAY_ID,
    PANE_ID,
    SLOT,
    FakeWindow,
    Kitty,
    box_at_top_centre,
    hear_focus,
)
from kitty_float import host
from kitty_float.geometry import Anchor, Rect
from kitty_float.host import (
    FLOAT_MARK,
    GAVE_WAY_MARK,
    Kind,
    KittyInternalsMissing,
    KittyWindow,
    LeaderChordTarget,
    Placement,
    claim,
    claim_unfloated,
    leader_chord_target,
    open_placed,
    pressed_again,
)
from kitty_float.protocol import BOX_VAR, BoxSize

ARGV = ("kitty-picker", "/run/rows.json")
SIZE = BoxSize(60, 5)


class Launcher:
    """What a launcher gives open_placed: a size for the tab area, a handler that records the user vars, and a kind."""

    def __init__(self, size: BoxSize = SIZE, anchor: Anchor = Anchor.TOP_CENTRE) -> None:
        self.size = size
        self.anchor = anchor
        self.areas: list[BoxSize] = []
        self.user_vars: list[tuple[KittyWindow, str, str | None]] = []
        self.failing = False

    def placement(self) -> Placement:
        return Placement(self._size, self.anchor, self._on_user_var, ERROR_TITLE)

    def open(self, kitty: Kitty, over: int, kind: str = "placed") -> FakeWindow | None:
        """claim then open_placed over window `over`, as a launcher opens its float; None when nothing may open."""
        claimed = claim(kitty.boss, over, Kind(kind, gives_way_to_leader_chord=True), ERROR_TITLE)
        if claimed is None:
            return None
        overlay = open_placed(kitty.boss, claimed, ARGV, self.placement(), kitty.internals)
        assert isinstance(overlay, FakeWindow)
        return overlay

    def _size(self, area: BoxSize) -> BoxSize:
        self.areas.append(area)
        return self.size

    def _on_user_var(self, overlay: KittyWindow, key: str, value: str | None) -> None:
        if self.failing:
            raise RuntimeError("the launcher failed")
        self.user_vars.append((overlay, key, value))


def _open(kitty: Kitty, launcher: Launcher) -> FakeWindow:
    overlay = launcher.open(kitty, PANE_ID)
    assert overlay is not None
    return kitty.boss.window_id_map[OVERLAY_ID]


class PlacedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty = Kitty()
        self.launcher = Launcher()
        self.overlay = _open(self.kitty, self.launcher)

    def test_launches_the_program_in_an_overlay_over_the_pane(self) -> None:
        self.assertEqual(self.kitty.launched, [["--type=overlay", f"--next-to=id:{PANE_ID}", *ARGV]])

    def test_sizes_the_box_from_the_tab_area_in_cells(self) -> None:
        self.assertEqual(self.launcher.areas, [BoxSize(80, 30)])

    def test_shows_the_box_at_the_top_centre_on_the_first_layout(self) -> None:
        self.assertTrue(self.overlay.rendered)
        self.assertEqual(self.overlay.screen, box_at_top_centre(60, 5))
        self.assertEqual(self.overlay.geometry, SLOT)
        self.assertFalse(self.overlay.show_title_bar)

    def test_size_requests_are_ignored(self) -> None:
        layouts = self.kitty.tab.layouts
        self.overlay.set_user_var(BOX_VAR, "30x10")
        self.assertEqual(self.kitty.tab.layouts, layouts)
        self.assertEqual(self.overlay.screen, box_at_top_centre(60, 5))
        self.assertEqual(self.launcher.user_vars, [])

    def test_keeps_its_size_and_anchor_when_the_tab_area_changes(self) -> None:
        smaller = Rect(0, 0, 70 * 10, 20 * 20)
        self.kitty.tab.current_layout.area = smaller
        self.kitty.tab.relayout()
        self.assertEqual(self.overlay.screen, box_at_top_centre(60, 5, smaller))

    def test_is_shrunk_to_fit_a_small_tab_area(self) -> None:
        small = Rect(0, 0, 40 * 10, 4 * 20)
        self.kitty.tab.current_layout.area = small
        self.kitty.tab.relayout()
        self.assertEqual(self.overlay.screen, box_at_top_centre(38, 2, small))

    def test_other_user_vars_go_to_the_launcher_with_the_overlay(self) -> None:
        self.overlay.set_user_var("kitty_picker", '{"version":1,"run":3}')
        self.assertEqual(self.launcher.user_vars, [(self.overlay, "kitty_picker", '{"version":1,"run":3}')])

    def test_closing_undoes_every_patch(self) -> None:
        self.kitty.close(self.overlay)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertNotIn("set_geometry", vars(self.overlay))
        self.assertEqual(self.overlay.watchers.on_set_user_var, [])
        self.assertEqual(self.kitty.last_borders(), BORDERS)


class PlacedFailureTest(unittest.TestCase):
    def test_a_failing_launcher_closes_the_float_and_shows_in_kittys_error_window(self) -> None:
        kitty = Kitty()
        launcher = Launcher()
        overlay = _open(kitty, launcher)
        launcher.failing = True

        overlay.set_user_var("kitty_picker", "{}")

        self.assertEqual(kitty.boss.closing, [overlay])
        self.assertFalse(overlay.rendered)
        kitty.tick()
        ((title, report),) = kitty.boss.errors
        self.assertEqual(title, ERROR_TITLE)
        self.assertIn("the launcher failed", report)
        self.assertNotIn(FLOAT_MARK, vars(kitty.tab))


class KindTest(unittest.TestCase):
    """A float opening in a tab that floats one (its key pressed in that float): the open one hands its window back at
    once, and one of another kind opens over that window in the same call. What raises while it opens raises to its
    launcher (the Pickers' kitten shows it: test_picker_kitten)."""

    def setUp(self) -> None:
        self.kitty = Kitty()
        self.floated = self.kitty.open_overlay()
        self.launcher = Launcher()
        self.focus = hear_focus(self.kitty.pane, self.floated)

    def open_in_the_float(self, kind: str = "placed") -> FakeWindow | None:
        """open_placed over the focused float, as a key map runs it."""
        return self.launcher.open(self.kitty, OVERLAY_ID, kind)

    def test_another_kind_hands_the_float_back_then_opens_over_its_window_in_the_same_call(self) -> None:
        placed = self.open_in_the_float()

        assert placed is not None, "nothing opened in the key's call"
        self.assertEqual(self.kitty.boss.reorders, [(PANE_ID, False, False)], "moved with the float's patches off")
        self.assertEqual(self.kitty.boss.closing, [self.floated])
        self.assertEqual(self.kitty.launched[-1][:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
        self.assertEqual(self.kitty.tab.group, [self.floated, self.kitty.pane, placed])
        self.assertEqual(self.kitty.boss.active_window_id, placed.id)
        self.assertEqual(self.focus, [(OVERLAY_ID, False), (PANE_ID, True), (PANE_ID, False)])
        self.assertEqual(placed.screen, box_at_top_centre(60, 5))
        self.assertEqual(self.kitty.boss.errors, [])

    def test_kitty_removing_the_float_that_handed_over_moves_no_focus_and_leaves_the_new_one_floating(self) -> None:
        placed = self.open_in_the_float()
        assert placed is not None
        floating, focus = vars(self.kitty.tab)[FLOAT_MARK], list(self.focus)

        self.kitty.close(self.floated)

        self.assertEqual(self.focus, focus)
        self.assertEqual(self.kitty.boss.active_window_id, placed.id)
        self.assertIs(vars(self.kitty.tab)[FLOAT_MARK], floating)
        self.assertTrue(placed.rendered)
        self.assertEqual(placed.screen, box_at_top_centre(60, 5))

    def test_the_same_kind_only_closes_the_float_handing_its_window_back_in_the_call(self) -> None:
        self.assertIsNone(self.kitty.open(over=OVERLAY_ID))

        self.assertEqual(self.kitty.boss.closing, [self.floated])
        self.assertEqual(self.kitty.boss.reorders, [(PANE_ID, False, False)])
        self.assertEqual(self.kitty.boss.active_window_id, PANE_ID)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertEqual(len(self.kitty.launched), 1)

    def test_each_key_acts_on_the_float_open_then(self) -> None:
        """Keys pressed before kitty removed the floats: another kind opens in its place, then that one's own key
        closes it, both handing the window back."""
        placed = self.open_in_the_float()
        assert placed is not None

        self.assertIsNone(self.launcher.open(self.kitty, placed.id))

        self.assertEqual(self.kitty.boss.closing, [self.floated, placed])
        self.assertEqual(self.kitty.boss.reorders, [(PANE_ID, False, False)] * 2)
        self.assertEqual(self.kitty.boss.active_window_id, PANE_ID)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertEqual(len(self.kitty.launched), 2)

    def test_a_window_closed_before_the_float_could_open_over_it_shows_why_and_opens_nothing(self) -> None:
        del self.kitty.boss.window_id_map[PANE_ID]

        self.assertIsNone(self.open_in_the_float())

        message = f"The window (id {PANE_ID}) closed before the float could open over it."
        self.assertEqual(self.kitty.boss.errors, [(ERROR_TITLE, message)])
        self.assertEqual((len(self.kitty.launched), self.kitty.boss.reorders), (1, []))
        self.assertEqual(self.kitty.boss.closing, [self.floated])
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))


class PressedAgainTest(unittest.TestCase):
    """While a Leader chord's leaf runs after a float of the kind named gave way to the chord: a float of that kind
    opens nothing over the Target window, any other opens, and afterwards the window is as it was."""

    def setUp(self) -> None:
        self.kitty = Kitty()
        self.launcher = Launcher()

    def test_the_replaced_kind_opens_nothing_over_the_window(self) -> None:
        with pressed_again(self.kitty.pane, "placed"):
            self.assertIsNone(self.launcher.open(self.kitty, PANE_ID))
        self.assertEqual(self.kitty.launched, [])
        self.assertNotIn(GAVE_WAY_MARK, vars(self.kitty.pane))

    def test_another_kind_opens(self) -> None:
        with pressed_again(self.kitty.pane, "another"):
            self.assertIsNotNone(self.launcher.open(self.kitty, PANE_ID))

    def test_afterwards_the_kind_opens_again(self) -> None:
        with pressed_again(self.kitty.pane, "placed"):
            pass
        self.assertIsNotNone(self.launcher.open(self.kitty, PANE_ID))

    def test_the_window_keeps_its_own_attribute_of_that_name(self) -> None:
        setattr(self.kitty.pane, GAVE_WAY_MARK, "kept")
        with pressed_again(self.kitty.pane, "placed"):
            pass
        self.assertEqual(vars(self.kitty.pane)[GAVE_WAY_MARK], "kept")


class ModuleCopyTest(unittest.TestCase):
    """kitten_loading imports kitty_float afresh for each kitten, so a tab may float another copy's Float, maybe one
    from before the switch at once (no hand_over), which is asked through its give_way_to_leader_chord."""

    def setUp(self) -> None:
        self.kitty = Kitty()
        self.launcher = Launcher()

    def test_a_float_of_another_copy_of_the_host_hands_over_and_this_one_opens_in_the_same_call(self) -> None:
        floated = _open_with_host_copy(self, self.kitty, "another", ["another"])

        placed = self.launcher.open(self.kitty, OVERLAY_ID)

        assert placed is not None, "nothing opened in the key's call"
        self.assertEqual(self.kitty.boss.closing, [floated])
        self.assertEqual(self.kitty.boss.reorders, [(PANE_ID, False, False)])
        self.assertEqual(self.kitty.tab.group, [floated, self.kitty.pane, placed])
        self.assertEqual(self.kitty.boss.active_window_id, placed.id)

    def test_an_older_float_that_hands_its_window_back_to_the_leader_chord_gives_way_to_another_kind(self) -> None:
        older = self.float_from_before_the_switch(hands_back=True)

        placed = self.launcher.open(self.kitty, PANE_ID)

        assert placed is not None, "nothing opened in the key's call"
        self.assertEqual(older.asked, 1)
        self.assertEqual(self.kitty.launched[-1][:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
        self.assertIsNot(vars(self.kitty.tab)[FLOAT_MARK], older)

    def test_an_older_float_of_the_same_kind_only_closes(self) -> None:
        older = self.float_from_before_the_switch(hands_back=True, kind="placed")

        self.assertIsNone(self.launcher.open(self.kitty, PANE_ID))

        self.assertEqual((older.asked, self.kitty.launched), (1, []))
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))

    def test_an_older_float_that_only_marks_its_overlay_for_close_is_not_floated_over(self) -> None:
        """A copy from before zero-wait issue 03: its patches still on, a float opened now would break their order."""
        older = self.float_from_before_the_switch(hands_back=False)

        self.assertIsNone(self.launcher.open(self.kitty, PANE_ID))

        self.assertEqual((older.asked, self.kitty.launched), (1, []))
        self.assertIs(vars(self.kitty.tab)[FLOAT_MARK], older)

    def test_an_older_float_the_key_was_not_pressed_in_stays_open_and_nothing_opens(self) -> None:
        older = self.float_from_before_the_switch(hands_back=True, pressed_in=False)

        self.assertIsNone(self.launcher.open(self.kitty, PANE_ID))

        self.assertEqual((older.asked, self.kitty.launched), (1, []))
        self.assertIs(vars(self.kitty.tab)[FLOAT_MARK], older)

    def test_a_float_from_before_the_leader_chord_stays_open_and_nothing_opens(self) -> None:
        older = _FloatFromBeforeTheLeaderChord()
        setattr(self.kitty.tab, FLOAT_MARK, older)

        self.assertIsNone(self.launcher.open(self.kitty, PANE_ID))

        self.assertEqual((older.asked, self.kitty.launched), ([], []))
        self.assertIs(vars(self.kitty.tab)[FLOAT_MARK], older)

    def test_an_older_float_gives_a_float_that_opens_only_while_nothing_floats_no_claim_and_stays_open(self) -> None:
        """The Which-key popup's claim (claim_unfloated) refuses a float that has no hand_over, asking it nothing."""
        older = self.float_from_before_the_switch(hands_back=True)

        claimed = claim_unfloated(self.kitty.boss, PANE_ID, Kind("which-key popup", gives_way_to_leader_chord=True))

        self.assertIsNone(claimed)
        self.assertEqual((older.asked, self.kitty.boss.closing), (0, []))
        self.assertIs(vars(self.kitty.tab)[FLOAT_MARK], older)

    def float_from_before_the_switch(
        self, *, hands_back: bool, kind: str = "older", pressed_in: bool = True
    ) -> _FloatFromBeforeTheSwitch:
        older = _FloatFromBeforeTheSwitch(self.kitty, kind, hands_back=hands_back, pressed_in=pressed_in)
        setattr(self.kitty.tab, FLOAT_MARK, older)
        return older


def _open_with_host_copy(case: unittest.TestCase, kitty: Kitty, kind: str, argv: list[str]) -> FakeWindow:
    """A float of kind `kind` running `argv` over the pane, claimed and opened by a second copy of the host."""
    copy = _host_copy(case)
    claim_copy: object = vars(copy)["claim"]
    open_float_copy: object = vars(copy)["open_float"]
    kind_copy: object = vars(copy)["Kind"]
    assert isinstance(claim_copy, FunctionType) and isinstance(open_float_copy, FunctionType)
    assert isinstance(kind_copy, type)
    claimed = claim_copy(kitty.boss, PANE_ID, kind_copy(kind, gives_way_to_leader_chord=True), ERROR_TITLE)
    overlay = open_float_copy(kitty.boss, claimed, argv, kitty.internals, ERROR_TITLE)
    assert isinstance(overlay, FakeWindow)
    return overlay


def _host_copy(case: unittest.TestCase) -> ModuleType:
    """A second copy of kitty_float.host, as kitten_loading imports one for another kitten."""
    assert host.__file__ is not None
    spec = importlib.util.spec_from_file_location("kitty_float_host_copy", host.__file__)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    case.enterContext(mock.patch.dict(sys.modules, {spec.name: module}))
    spec.loader.exec_module(module)
    return module


RELIED_ON_BY = "the test's Leader chord"


class LeaderChordTest(unittest.TestCase):
    """The launcher's key pressed in a tab that floats a float: whether the float gives way is its kind's to say. One
    that does, pressed in it, hands its Target window back at once with nothing in its place and hands the chord its
    Target window and kind; one that does not, or one pressed in another window of its tab, stays open and the chord
    targets the window pressed in."""

    def setUp(self) -> None:
        self.kitty = Kitty()

    def target(self, window_id: int) -> LeaderChordTarget:
        return leader_chord_target(self.kitty.boss, window_id, RELIED_ON_BY)

    def test_a_kind_that_gives_way_hands_its_target_window_back_in_the_call_and_the_chord_takes_it_and_its_kind(
        self,
    ) -> None:
        overlay = self.kitty.open_overlay()

        self.assertEqual(self.target(OVERLAY_ID), LeaderChordTarget(PANE_ID, "stub --flag"))

        self.assertEqual(self.kitty.boss.reorders, [(PANE_ID, False, False)], "moved with the float's patches off")
        self.assertEqual(self.kitty.boss.active_window_id, PANE_ID)
        self.assertTrue(self.kitty.pane.visible and self.kitty.pane.rendered)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab), "the tab floats nothing before kitty removes the overlay")
        self.assertEqual(self.kitty.boss.closing, [overlay])
        self.kitty.close(overlay)
        self.kitty.tick()
        self.assertEqual(len(self.kitty.launched), 1, "nothing opens in its place")
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertEqual(self.kitty.boss.errors, [])

    def test_a_kind_that_does_not_give_way_stays_open_and_the_chord_targets_the_window_pressed_in(self) -> None:
        self.kitty.open(gives_way_to_leader_chord=False)

        self.assertEqual(self.target(OVERLAY_ID), LeaderChordTarget(OVERLAY_ID, None))

        self.assertEqual((self.kitty.boss.closing, self.kitty.boss.reorders), ([], []))
        self.assertIn(FLOAT_MARK, vars(self.kitty.tab))

    def test_a_kind_that_gives_way_pressed_in_another_window_of_its_tab_stays_open_and_the_chord_targets_that(
        self,
    ) -> None:
        """The popup of an ended chord, closing while another pane has focus, draws no new chord back over its old
        Target window."""
        self.kitty.open()
        self.kitty.boss.activate(self.kitty.boss.window_id_map[OTHER_PANE_ID])

        self.assertEqual(self.target(OTHER_PANE_ID), LeaderChordTarget(OTHER_PANE_ID, None))

        self.assertEqual((self.kitty.boss.closing, self.kitty.boss.reorders), ([], []))
        self.assertIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertEqual(self.kitty.boss.active_window_id, OTHER_PANE_ID)

    def test_with_no_float_the_chord_targets_the_window_pressed_in(self) -> None:
        for window_id in (PANE_ID, 0):  # 0: no window had focus
            with self.subTest(window_id=window_id):
                self.assertEqual(self.target(window_id), LeaderChordTarget(window_id, None))
        self.assertEqual(self.kitty.boss.closing, [])

    def test_after_a_switch_the_leader_key_in_the_new_float_hands_that_one_back_and_the_chord_takes_its_kind(
        self,
    ) -> None:
        overlay = self.kitty.open_overlay()
        placed = Launcher().open(self.kitty, OVERLAY_ID)
        assert placed is not None

        self.assertEqual(self.target(placed.id), LeaderChordTarget(PANE_ID, "placed"))

        self.assertEqual(self.kitty.boss.closing, [overlay, placed])
        self.assertEqual(self.kitty.boss.active_window_id, PANE_ID)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertEqual(len(self.kitty.launched), 2)

    def test_a_float_of_another_copy_of_the_host_gives_way(self) -> None:
        overlay = _open_with_host_copy(self, self.kitty, "picker commands", ["picker"])

        self.assertEqual(self.target(OVERLAY_ID), LeaderChordTarget(PANE_ID, "picker commands"))
        self.assertEqual(self.kitty.boss.closing, [overlay])

    def test_a_float_of_a_copy_from_before_the_leader_chord_does_not_give_way(self) -> None:
        older = _FloatFromBeforeTheLeaderChord()
        setattr(self.kitty.tab, FLOAT_MARK, older)

        self.assertEqual(self.target(PANE_ID), LeaderChordTarget(PANE_ID, None))

        self.assertEqual((older.asked, self.kitty.boss.closing), ([], []))

    def assertNamedBeforeAnythingCloses(self, name: str, raised: KittyInternalsMissing) -> None:
        self.assertEqual(str(raised), f"kitty has no `{name}`, which {RELIED_ON_BY} relies on")
        self.assertEqual(self.kitty.boss.closing, [])
        self.assertIn(FLOAT_MARK, vars(self.kitty.tab))

    def test_a_boss_without_mark_window_for_close_is_named_before_anything_closes(self) -> None:
        self.kitty.open()
        boss = _BossWithoutClose(self.kitty.boss.window_id_map)

        with self.assertRaises(KittyInternalsMissing) as raised:
            leader_chord_target(boss, OVERLAY_ID, RELIED_ON_BY)  # pyright: ignore[reportArgumentType] -- a Boss kitty changed

        self.assertNamedBeforeAnythingCloses("Boss.mark_window_for_close", raised.exception)

    def test_a_window_without_tabref_is_named_before_anything_closes(self) -> None:
        overlay = self.kitty.open_overlay()
        del overlay.tabref  # a Window kitty changed

        with self.assertRaises(KittyInternalsMissing) as raised:
            self.target(OVERLAY_ID)

        self.assertNamedBeforeAnythingCloses("Window.tabref", raised.exception)


class _FloatFromBeforeTheLeaderChord:
    """A Float made by a copy of the host from before the Leader chord: it only gives way to another float."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def give_way(self, kind: Kind, _error_title: str) -> None:
        self.asked.append(kind.name)


class _FloatFromBeforeTheSwitch:
    """A Float made by a copy of the host from before the switch at once, floating over the pane: a give_way that would
    read the gone Kind.reopen, and give_way_to_leader_chord, which (since zero-wait issue 03) hands the pane back,
    the tab floating nothing in the call, or (before it) only marks the overlay for close."""

    def __init__(self, kitty: Kitty, kind: str, *, hands_back: bool, pressed_in: bool) -> None:
        self._kitty = kitty
        self._kind = kind
        self._hands_back = hands_back
        self._pressed_in = pressed_in
        self.asked = 0

    def give_way(self, kind: Kind, _error_title: str) -> None:
        raise AssertionError(f"give_way read {kind}'s gone reopen")

    def give_way_to_leader_chord(self) -> tuple[int, str] | None:
        self.asked += 1
        if not self._pressed_in:
            return None
        if self._hands_back:
            delattr(self._kitty.tab, FLOAT_MARK)
        return PANE_ID, self._kind


class _BossWithoutClose:
    """kitty's Boss without `mark_window_for_close`."""

    def __init__(self, window_id_map: dict[int, FakeWindow]) -> None:
        self.window_id_map = window_id_map


if __name__ == "__main__":
    unittest.main()

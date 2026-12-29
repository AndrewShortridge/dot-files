"""The float host against fake kitty objects that lay a tab out the way kitty 0.51.1 does (float_fakes)."""

from __future__ import annotations

import sys
import unittest
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import ModuleType
from typing import NamedTuple
from unittest import mock

from float_fakes import (
    BLANK,
    BORDERS,
    BORDERS_WITHOUT_THE_PANE,
    BOTTOM_RIGHT_OUTLINE,
    ERROR_TITLE,
    LEFT_OUTLINE,
    OTHER_PANE_ID,
    OVERLAY_ID,
    PANE_ID,
    SLOT,
    TOP_RIGHT_OUTLINE,
    Border,
    FakeBoss,
    FakeTab,
    FakeWindow,
    Geometry,
    Kitty,
    box_at_bottom_right,
    hear_focus,
)
from kitty_float.geometry import CellSize, Rect, square_outlines_under
from kitty_float.host import (
    FLOAT_MARK,
    Claim,
    Kind,
    KittyInternalsMissing,
    KittyWindow,
    claim_unfloated,
    hand_back,
    load_internals,
)
from kitty_float.protocol import AREA_ENV, BOX_VAR, BoxSize


class HiddenUntilRequestTest(unittest.TestCase):
    def test_launches_an_overlay_over_the_pane_with_the_largest_box_in_its_environment(self) -> None:
        kitty = Kitty()
        kitty.open(["stub", "--flag"])
        (args,) = kitty.launched
        self.assertEqual(
            list(args),
            [
                "--type=overlay",
                f"--next-to=id:{PANE_ID}",
                f"--env={AREA_ENV}=78x28",
                "stub",
                "--flag",
            ],
        )

    def test_the_overlay_is_not_rendered_and_the_pane_shows_as_before(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        self.assertFalse(overlay.rendered)
        self.assertEqual(overlay.screen, SLOT)
        self.assertTrue(kitty.pane.visible)
        self.assertTrue(kitty.pane.rendered)

    def test_the_pane_group_stays_visible_so_its_outline_stays(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        self.assertTrue(overlay.visible)
        self.assertEqual(kitty.last_borders(), BORDERS)

    def test_the_overlay_stays_unrendered_when_kitty_shows_its_slot_again(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        for group_visible in (False, True):  # e.g. the stack layout showing another group, then this one
            kitty.tab.group_visible = group_visible
            kitty.tab.relayout()
        self.assertTrue(overlay.visible)
        self.assertFalse(overlay.rendered)
        self.assertTrue(kitty.pane.rendered)

    def test_other_user_vars_and_malformed_sizes_change_nothing(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        layouts = kitty.tab.layouts
        overlay.set_user_var("other", "10x5")
        overlay.set_user_var(BOX_VAR, "10 by 5")
        overlay.set_user_var(BOX_VAR, "0x5")
        self.assertEqual(kitty.tab.layouts, layouts)
        self.assertFalse(overlay.rendered)


class LauncherUserVarTest(unittest.TestCase):
    """A float that asks for its size hands every other user var its program sets to its launcher's handler."""

    def setUp(self) -> None:
        self.kitty = Kitty()
        self.heard: list[tuple[KittyWindow, str, str | None]] = []
        self.kitty.open(on_user_var=lambda overlay, key, value: self.heard.append((overlay, key, value)))
        self.overlay = self.kitty.boss.window_id_map[OVERLAY_ID]

    def test_other_user_vars_go_to_the_handler_and_size_requests_to_the_box(self) -> None:
        self.overlay.set_user_var("other", "10x5")
        self.overlay.set_user_var(BOX_VAR, "30x10")
        self.assertEqual(self.heard, [(self.overlay, "other", "10x5")])
        self.assertEqual(self.overlay.screen, box_at_bottom_right(30, 10))

    def test_the_handler_hears_nothing_once_the_float_closes(self) -> None:
        self.kitty.cell = CellSize(0, 0)  # placing the box fails, which closes the float
        self.overlay.set_user_var(BOX_VAR, "30x10")
        self.overlay.set_user_var("other", "1")
        self.assertEqual(self.heard, [])


class BoxTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty = Kitty()
        self.overlay = self.kitty.open_overlay()
        self.overlay.set_user_var(BOX_VAR, "30x10")

    def test_a_request_shows_the_overlay_as_the_box_and_keeps_its_slot_for_kitty(self) -> None:
        self.assertTrue(self.overlay.rendered)
        self.assertEqual(self.overlay.refreshes, 1)
        self.assertEqual(self.overlay.screen, box_at_bottom_right(30, 10))
        self.assertEqual(self.overlay.geometry, SLOT)
        self.assertFalse(self.overlay.show_title_bar)
        self.assertTrue(self.kitty.pane.rendered)
        self.assertEqual(self.kitty.pane.screen, SLOT)

    def test_a_new_request_resizes_the_box_and_a_repeated_one_lays_nothing_out(self) -> None:
        self.overlay.set_user_var(BOX_VAR, "50x20")
        self.assertEqual(self.overlay.screen, box_at_bottom_right(50, 20))
        layouts = self.kitty.tab.layouts
        self.overlay.set_user_var(BOX_VAR, "50x20")
        self.assertEqual(self.kitty.tab.layouts, layouts)

    def test_a_request_bigger_than_the_tab_area_is_clamped(self) -> None:
        self.overlay.set_user_var(BOX_VAR, "500x500")
        self.assertEqual(self.overlay.screen, box_at_bottom_right(78, 28))

    def test_stays_anchored_when_the_tab_area_changes(self) -> None:
        smaller = Rect(0, 0, 60 * 10, 20 * 20)
        self.kitty.tab.current_layout.area = smaller
        self.kitty.tab.relayout()
        self.assertEqual(self.overlay.screen, box_at_bottom_right(30, 10, smaller))

    def test_the_box_and_the_pane_hide_with_the_slot_and_come_back_with_it(self) -> None:
        self.kitty.tab.group_visible = False  # e.g. another group is active in the stack layout
        self.kitty.tab.relayout()
        self.assertFalse(self.kitty.pane.rendered)
        self.assertFalse(self.overlay.rendered)
        self.assertEqual(self.kitty.last_borders(), BORDERS_WITHOUT_THE_PANE)  # nothing squared under a hidden box

        self.kitty.tab.group_visible = True
        self.kitty.tab.relayout()
        self.assertTrue(self.kitty.pane.rendered)
        self.assertTrue(self.overlay.rendered)

    def test_rounded_outlines_under_the_box_are_drawn_square_before_the_windows(self) -> None:
        # The 30x10 box spans x 490..790, y 360..580: over the bottom-right pane's outline only.
        self.assertEqual(
            self.kitty.last_borders(),
            [
                BLANK,
                *LEFT_OUTLINE,
                *TOP_RIGHT_OUTLINE,
                *(edge._replace(render=True) for edge in BOTTOM_RIGHT_OUTLINE[:4]),
                BOTTOM_RIGHT_OUTLINE[4]._replace(radius=0),
            ],
        )

    def test_a_destroyed_pane_is_left_alone(self) -> None:
        self.kitty.pane.destroyed = True  # its program died under the overlay
        self.kitty.tab.group_visible = False
        self.kitty.tab.relayout()
        self.kitty.tab.group_visible = True
        self.kitty.tab.relayout()
        self.assertTrue(self.overlay.rendered)


class CloseTest(unittest.TestCase):
    def test_closing_undoes_every_patch_exactly(self) -> None:
        kitty = Kitty()
        pane_before, tab_before = dict(vars(kitty.pane)), dict(vars(kitty.tab))
        module_before = dict(vars(kitty.borders_module))
        overlay = kitty.open_overlay()
        overlay_before = {name for name in vars(overlay) if name not in {"set_geometry", "set_visible_in_layout"}}
        overlay.set_user_var(BOX_VAR, "30x10")

        kitty.close(overlay)

        # The pane was refreshed once, as it rendered again under the hidden overlay.
        self.assertEqual(vars(kitty.pane), pane_before | {"screen": SLOT, "geometry": SLOT, "refreshes": 1})
        self.assertEqual(vars(kitty.tab), tab_before | {"layouts": kitty.tab.layouts, "group": kitty.tab.group})
        self.assertEqual(vars(kitty.borders_module), module_before)
        self.assertEqual(set(vars(overlay)), overlay_before)
        self.assertEqual(overlay.watchers.on_set_user_var, [])

    def test_after_closing_the_tab_lays_out_as_kitty_alone(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        overlay.set_user_var(BOX_VAR, "30x10")
        kitty.close(overlay)
        self.assertTrue(kitty.pane.visible)
        self.assertTrue(kitty.pane.rendered)
        self.assertEqual(kitty.last_borders(), BORDERS)


class HandBackTest(unittest.TestCase):
    """A float closed to run something after it (hand_back): its window handed back in the same call, then the overlay
    marked for close."""

    def setUp(self) -> None:
        self.kitty = Kitty()
        self.overlay = self.kitty.open_overlay()
        self.overlay.set_user_var(BOX_VAR, "30x10")
        self.focus = hear_focus(self.kitty.pane, self.overlay)

    def test_it_undoes_the_patches_then_moves_the_window_to_the_top_of_its_group_then_marks_the_overlay(self) -> None:
        kitty = Kitty()
        boss = _OrderedBoss(kitty.boss.window_id_map, active_window_id=PANE_ID)
        kitty.boss = boss
        overlay = kitty.open_overlay()

        hand_back(boss, overlay)

        self.assertEqual(boss.reorders, [(PANE_ID, False, False)], "moved with the float's patches still on")
        self.assertEqual(boss.closing_after, [1], "marked for close before the window was moved back")
        self.assertEqual(boss.closing, [overlay])

    def test_in_that_call_the_window_is_kittys_active_window_drawn_whole_and_the_box_gone(self) -> None:
        hand_back(self.kitty.boss, self.overlay)

        self.assertEqual(self.kitty.boss.active_window_id, PANE_ID)
        self.assertEqual(self.kitty.tab.group, [self.overlay, self.kitty.pane])
        self.assertEqual(self.focus, [(OVERLAY_ID, False), (PANE_ID, True)])
        self.assertTrue(self.kitty.pane.visible and self.kitty.pane.rendered)
        self.assertFalse(self.overlay.visible or self.overlay.rendered)
        self.assertEqual(self.kitty.last_borders(), BORDERS)
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertEqual(self.overlay.watchers.on_set_user_var, [])

    def test_kitty_removing_the_overlay_later_moves_no_focus_and_undoes_nothing_more(self) -> None:
        hand_back(self.kitty.boss, self.overlay)
        focus, borders = list(self.focus), self.kitty.last_borders()

        self.kitty.close(self.overlay)

        self.assertEqual(self.focus, focus)
        self.assertEqual(self.kitty.boss.active_window_id, PANE_ID)
        self.assertEqual(self.kitty.last_borders(), borders)
        self.assertEqual(self.kitty.boss.errors, [])

    def test_an_overlay_that_is_not_kittys_active_window_is_released_and_closed_moving_nothing(self) -> None:
        self.kitty.boss.active_window_id = OTHER_PANE_ID  # its tab in the background, or another pane focused

        hand_back(self.kitty.boss, self.overlay)

        self.assertEqual((self.kitty.boss.reorders, self.focus), ([], []))
        self.assertEqual(self.kitty.boss.closing, [self.overlay])
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))

    def test_a_window_gone_from_kittys_window_map_is_not_moved(self) -> None:
        del self.kitty.boss.window_id_map[PANE_ID]

        hand_back(self.kitty.boss, self.overlay)

        self.assertEqual(self.kitty.boss.reorders, [])
        self.assertEqual(self.kitty.boss.closing, [self.overlay])
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))

    def test_a_switch_releases_the_float_then_moves_the_window_then_marks_the_overlay_then_opens_the_new_one(
        self,
    ) -> None:
        kitty = Kitty()
        boss = _OrderedBoss(kitty.boss.window_id_map, active_window_id=PANE_ID)
        kitty.boss = boss
        overlay = kitty.open_overlay()
        launches = len(kitty.launched)

        another = kitty.open(("another", "float"), over=OVERLAY_ID)

        self.assertEqual(boss.reorders, [(PANE_ID, False, False)], "moved with the float's patches still on")
        self.assertEqual(boss.closing_after, [1], "marked for close before the window was moved back")
        self.assertEqual(boss.closing, [overlay])
        self.assertEqual(len(kitty.launched), launches + 1)
        self.assertIs(boss.active_window, another, "the new float opened after the hand back")

    def test_an_overlay_its_tab_no_longer_floats_is_only_marked_leaving_the_float_that_took_its_place(self) -> None:
        hand_back(self.kitty.boss, self.overlay)
        after = self.kitty.open(("another", "float"))
        assert after is not None
        floating = vars(self.kitty.tab)[FLOAT_MARK]

        hand_back(self.kitty.boss, self.overlay)

        self.assertIs(vars(self.kitty.tab)[FLOAT_MARK], floating)
        self.assertEqual(self.kitty.boss.closing, [self.overlay, self.overlay])
        self.assertEqual(self.kitty.boss.active_window_id, after.id)


class OneFloatPerTabTest(unittest.TestCase):
    """The leader pressed again in a tab with an open float closes that float instead of opening another."""

    def test_the_leader_in_the_box_closes_it_instead_of_nesting_another(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        overlay.set_user_var(BOX_VAR, "30x10")

        self.assertIsNone(kitty.open(over=OVERLAY_ID))

        self.assertEqual(len(kitty.launched), 1)
        self.assertEqual(kitty.boss.closing, [overlay])

    def test_the_leader_in_another_pane_of_the_tab_closes_the_open_float(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()

        self.assertIsNone(kitty.open(over=OTHER_PANE_ID))

        self.assertEqual(len(kitty.launched), 1)
        self.assertEqual(kitty.boss.closing, [overlay])

    def test_its_key_twice_before_kitty_removed_the_float_closes_it_then_opens_it_again(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()

        self.assertIsNone(kitty.open(over=OVERLAY_ID))
        again = kitty.open()

        assert isinstance(again, FakeWindow), "the second press opened nothing"
        self.assertEqual(kitty.boss.closing, [overlay])
        self.assertEqual(kitty.tab.group, [overlay, kitty.pane, again])
        self.assertEqual(kitty.boss.active_window_id, again.id)

    def test_closes_leave_the_tab_as_kitty_had_it_whatever_their_order(self) -> None:
        # Leader in A, again in B (closing A's float), back to A and the leader, then the leader again in that float;
        # kitty removes the two overlays in either order.
        for first_removed in (0, 1):
            with self.subTest(first_removed=first_removed):
                kitty = Kitty()
                tab_before = dict(vars(kitty.tab))
                overlays = [kitty.open_overlay()]
                kitty.open(over=OTHER_PANE_ID)
                again = kitty.open()
                assert isinstance(again, FakeWindow)
                overlays.append(again)
                self.assertIsNone(kitty.open(over=again.id))

                kitty.close(overlays.pop(first_removed))
                kitty.close(overlays.pop())

                self.assertEqual(vars(kitty.tab), tab_before | {"layouts": kitty.tab.layouts})
                self.assertEqual(kitty.last_borders(), BORDERS)
                self.assertIsNotNone(kitty.open())  # the tab floats again


class UnfloatedClaimTest(unittest.TestCase):
    """A float that opens only while its tab floats nothing (the Which-key popup), never in another's place."""

    KIND = Kind("unfloated", gives_way_to_leader_chord=True)

    def test_a_tab_floating_something_gives_no_claim_and_its_float_stays_open(self) -> None:
        kitty = Kitty()
        kitty.open_overlay()

        self.assertIsNone(claim_unfloated(kitty.boss, PANE_ID, self.KIND))
        self.assertIsNone(claim_unfloated(kitty.boss, OTHER_PANE_ID, self.KIND))

        self.assertEqual(kitty.boss.closing, [])

    def test_a_tab_floating_nothing_gives_the_window_and_its_tab(self) -> None:
        kitty = Kitty()

        claimed = claim_unfloated(kitty.boss, PANE_ID, self.KIND)

        self.assertEqual(claimed, Claim(kitty.pane, kitty.tab, self.KIND))


class MovedToAnotherTabTest(unittest.TestCase):
    def test_the_float_closes_when_kitty_moves_the_overlay_to_another_tab(self) -> None:
        kitty = Kitty()
        tab_before = dict(vars(kitty.tab))
        overlay = kitty.open_overlay()
        overlay.set_user_var(BOX_VAR, "30x10")
        other_tab = FakeTab(kitty.borders_module)

        # detach_window: the pane's group leaves the tab and is laid out in the other one.
        kitty.tab.group.clear()
        kitty.pane.tab = overlay.tab = other_tab
        other_tab.group.extend((kitty.pane, overlay))
        other_tab.relayout()

        self.assertEqual(kitty.boss.closing, [overlay])
        self.assertFalse(overlay.rendered)
        self.assertEqual(overlay.screen, SLOT)
        overlay.close()
        self.assertEqual(vars(kitty.tab), tab_before | {"layouts": kitty.tab.layouts, "group": []})


class FailureTest(unittest.TestCase):
    """A failure in a callback kitty makes closes the float, restores kitty, and shows in kitty's error window."""

    def assertClosedAndReported(self, kitty: Kitty, overlay: FakeWindow) -> None:
        self.assertEqual(kitty.boss.closing, [overlay])
        self.assertFalse(overlay.rendered)
        self.assertEqual(kitty.boss.errors, [])  # not while kitty lays the tab out
        kitty.tick()
        ((title, report),) = kitty.boss.errors
        self.assertEqual(title, ERROR_TITLE)
        self.assertIn("Traceback", report)
        self.assertNotIn(FLOAT_MARK, vars(kitty.tab))
        self.assertNotIn("set_visible_in_layout", vars(kitty.pane))
        self.assertNotIn("set_geometry", vars(overlay))
        self.assertEqual(overlay.watchers.on_set_user_var, [])

    def test_a_failing_layout_finishes_as_kitty_alone_would(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        kitty.cell = CellSize(0, 0)  # placing the box divides by the cell size

        overlay.set_user_var(BOX_VAR, "30x10")

        self.assertClosedAndReported(kitty, overlay)
        self.assertEqual(overlay.screen, SLOT)
        self.assertEqual(kitty.last_borders(), BORDERS)
        overlay.close()  # kitty runs the close actions again: nothing left to undo
        self.assertEqual(len(kitty.boss.errors), 1)

    def test_a_failing_request_is_reported_not_swallowed(self) -> None:
        kitty = Kitty()
        overlay = kitty.open_overlay()
        kitty.tab.relayout = _fail

        overlay.set_user_var(BOX_VAR, "30x10")

        self.assertClosedAndReported(kitty, overlay)

    def test_failing_borders_are_drawn_as_kitty_alone_would(self) -> None:
        kitty = Kitty()
        borders = kitty.tab.borders
        overlay = kitty.open_overlay()
        overlay.set_user_var(BOX_VAR, "30x10")
        borders.failures = 1

        kitty.tab.relayout()

        self.assertClosedAndReported(kitty, overlay)
        self.assertEqual(kitty.last_borders(), BORDERS)

    def test_a_failing_launcher_handler_is_reported_not_swallowed(self) -> None:
        kitty = Kitty()
        kitty.open(on_user_var=lambda _overlay, _key, _value: _fail())
        overlay = kitty.boss.window_id_map[OVERLAY_ID]

        overlay.set_user_var("other", "1")

        self.assertClosedAndReported(kitty, overlay)


class MissingInternalsTest(unittest.TestCase):
    def test_a_missing_boss_window_or_tab_internal_is_named_and_nothing_is_launched(self) -> None:
        cases: Mapping[str, Callable[[Kitty], None]] = {
            "boss.mark_window_for_close": lambda kitty: setattr(kitty, "boss", _BossWithoutClose(kitty.boss)),
            "boss.active_window": lambda kitty: setattr(kitty, "boss", _BossWithoutActiveWindow(kitty.boss)),
            "boss.set_active_window": lambda kitty: setattr(kitty, "boss", _BossWithoutSetActiveWindow(kitty.boss)),
            "tab.borders": lambda kitty: delattr(kitty.tab, "borders"),
            "tab.current_layout.tab_content_area": lambda kitty: setattr(kitty.tab, "current_layout", object()),
            "window.watchers.on_set_user_var": lambda kitty: setattr(kitty.pane, "watchers", object()),
            "window.actions_on_close": lambda kitty: delattr(kitty.pane, "actions_on_close"),
            "window.tab_id": lambda kitty: delattr(kitty.pane, "tab_id"),
        }
        for name, remove in cases.items():
            with self.subTest(name=name):
                kitty = Kitty()
                remove(kitty)
                with self.assertRaisesRegex(KittyInternalsMissing, f"`{name}`"):
                    kitty.open()
                self.assertEqual(kitty.launched, [])

    def test_loading_outside_kitty_names_the_missing_module(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, "`kitty.launch`"):
            load_internals()

    def test_loads_from_a_kitty_with_every_internal(self) -> None:
        with mock.patch.dict(sys.modules, _fake_kitty_modules()):
            internals = load_internals()
        self.assertEqual(internals.window_geometry(Rect(1, 2, 3, 4), BoxSize(5, 6)), Geometry(1, 2, 3, 4, 5, 6))
        self.assertEqual(internals.cell_size(1), CellSize(9, 18))

    def test_a_changed_shape_is_named(self) -> None:
        class ReorderedGeometry(NamedTuple):
            top: int
            left: int
            right: int
            bottom: int
            xnum: int
            ynum: int

        class SquareBorder(NamedTuple):
            left: int
            render: bool

        class NewLayout:
            def tab_content_area(self, all_windows: object, extra: int) -> None: ...

        cases = {
            "kitty.types.WindowGeometry(left, top, right, bottom, xnum, ynum)": (
                "kitty.types",
                "WindowGeometry",
                ReorderedGeometry,
            ),
            "kitty.borders.Border(render, radius)": ("kitty.borders", "Border", SquareBorder),
            "kitty.layout.base.Layout.tab_content_area(self, all_windows)": ("kitty.layout.base", "Layout", NewLayout),
        }
        for name, (module, attribute, changed) in cases.items():
            with self.subTest(name=name):
                modules = _fake_kitty_modules()
                vars(modules[module])[attribute] = changed
                with mock.patch.dict(sys.modules, modules), self.assertRaises(KittyInternalsMissing) as raised:
                    load_internals()
                self.assertIn(f"`{name}`", str(raised.exception))


class SquareOutlinesTest(unittest.TestCase):
    def test_leaves_everything_alone_when_the_box_overlaps_no_outline(self) -> None:
        self.assertEqual(square_outlines_under(BORDERS, Rect(900, 900, 950, 950)), BORDERS)


@dataclass
class _BossWithoutClose:
    boss: FakeBoss

    @property
    def window_id_map(self) -> dict[int, FakeWindow]:
        return self.boss.window_id_map

    def show_error(self, title: str, msg: str) -> None:
        self.boss.show_error(title, msg)


@dataclass
class _BossWithoutActiveWindow(_BossWithoutClose):
    def mark_window_for_close(self, q: KittyWindow) -> None:
        self.boss.mark_window_for_close(q)


@dataclass
class _BossWithoutSetActiveWindow(_BossWithoutActiveWindow):
    @property
    def active_window(self) -> FakeWindow | None:
        return self.boss.active_window


@dataclass
class _OrderedBoss(FakeBoss):
    """A FakeBoss recording, as each window is marked for close, how many set_active_window calls came before."""

    closing_after: list[int] = field(default_factory=list[int])

    def mark_window_for_close(self, q: KittyWindow) -> None:
        self.closing_after.append(len(self.reorders))
        super().mark_window_for_close(q)


def _fail() -> None:
    raise RuntimeError("relayout failed")


def _nothing(*_args: object, **_kwargs: object) -> None:
    """Any kitty function the loading test never calls."""


def _cell_size_for_window(_os_window_id: int) -> tuple[int, int]:
    return 9, 18


def _fake_kitty_modules() -> dict[str, ModuleType]:
    """kitty's modules with every internal the float loads, in kitty 0.51.1's shapes."""

    class Layout:
        def tab_content_area(self, all_windows: object) -> None: ...

    contents: dict[str, dict[str, object]] = {
        "kitty.launch": {"launch": _nothing, "parse_launch_args": _nothing},
        "kitty.types": {"WindowGeometry": Geometry},
        "kitty.fast_data_types": {
            "cell_size_for_window": _cell_size_for_window,
            "update_window_visibility": _nothing,
            "add_timer": _nothing,
        },
        "kitty.borders": {"set_borders_rects": _nothing, "Border": Border},
        "kitty.layout.base": {"Layout": Layout},
    }
    modules: dict[str, ModuleType] = {}
    for name, attributes in contents.items():
        module = modules[name] = ModuleType(name)
        vars(module).update(attributes)
    return modules

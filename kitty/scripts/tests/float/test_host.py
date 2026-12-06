"""The float host against fake kitty objects that lay a tab out the way kitty 0.51.1 does.

The fakes keep kitty's call order: a layout sets every window's visibility
(only the group's top window is visible), then gives every window in the group
the slot's geometry, then the tab computes its borders and sends them through
the borders module's `set_borders_rects`. As in kitty, a window has two
visibility flags: the layout's (`visible`, which kitty reads a group's
visibility off its top window, so a group whose top window is hidden loses its
outline) and the rendering's (`rendered`), which kitty's set_visible_in_layout
sets whenever the layout's flag changes.
"""

from __future__ import annotations

import sys
import unittest
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import ModuleType
from typing import NamedTuple
from unittest import mock

from kitty_float.geometry import BorderRect, CellSize, Rect, square_outlines_under
from kitty_float.host import (
    FLOAT_MARK,
    MARGIN_CELLS,
    KittyInternals,
    KittyInternalsMissing,
    KittyWindow,
    SendBorders,
    UserVarWatcher,
    WindowGeometry,
    load_internals,
    open_float,
)
from kitty_float.protocol import AREA_ENV, BOX_VAR, BoxSize

CELL = CellSize(10, 20)
AREA = Rect(0, 0, 80 * 10, 30 * 20)  # 80x30 cells
PANE_ID = 1
OVERLAY_ID = 2
OTHER_PANE_ID = 3
ERROR_TITLE = "float failed"


class Geometry(NamedTuple):
    left: int
    top: int
    right: int
    bottom: int
    xnum: int
    ynum: int


SLOT = Geometry(0, 0, 400, 600, 40, 30)  # the pane's slot: the left half of the tab


class Border(NamedTuple):
    """Mirrors kitty.borders.Border."""

    left: int
    top: int
    right: int
    bottom: int
    color: int = 0
    border_type: int = 0
    horizontal: bool = False
    render: bool = True
    radius: int = 0
    thickness: int = 0


def rounded_outline(left: int, top: int, right: int, bottom: int) -> list[Border]:
    """What kitty.borders.add_borders sends for one window with `window_border_radius`: 4 hidden edges, 1 outline."""
    return [
        Border(left, top, right, top + 2, horizontal=True, render=False),
        Border(left, bottom - 2, right, bottom, horizontal=True, render=False),
        Border(left, top, left + 2, bottom, render=False),
        Border(right - 2, top, right, bottom, render=False),
        Border(left, top, right, bottom, render=False, radius=7, thickness=2),
    ]


LEFT_OUTLINE = rounded_outline(0, 0, 400, 600)
"""The pane's outline, drawn while its group is visible."""
TOP_RIGHT_OUTLINE = rounded_outline(400, 0, 800, 300)
BOTTOM_RIGHT_OUTLINE = rounded_outline(400, 300, 800, 600)
BLANK = Border(0, 0, 800, 1)
BORDERS = [BLANK, *LEFT_OUTLINE, *TOP_RIGHT_OUTLINE, *BOTTOM_RIGHT_OUTLINE]
BORDERS_WITHOUT_THE_PANE = [BLANK, *TOP_RIGHT_OUTLINE, *BOTTOM_RIGHT_OUTLINE]


@dataclass
class FakeRegion:
    left: int
    top: int
    width: int
    height: int


@dataclass
class FakeLayout:
    area: Rect

    def tab_content_area(self, all_windows: object) -> FakeRegion:
        return FakeRegion(
            self.area.left, self.area.top, self.area.right - self.area.left, self.area.bottom - self.area.top
        )


class FakeBordersModule:
    """kitty.borders: tab borders reach kitty through its module-level `set_borders_rects`."""

    def __init__(self) -> None:
        self.sent: list[list[BorderRect]] = []
        self.set_borders_rects: SendBorders = self._send

    def _send(self, os_window_id: int, tab_id: int, rects: Sequence[BorderRect]) -> None:
        self.sent.append(list(rects))


@dataclass
class FakeBorders:
    """kitty.borders.Borders: an outline for every visible group; the pane's group is visible as its top window is."""

    module: FakeBordersModule
    tab: FakeTab
    failures: int = 0
    """How many of the next calls raise."""

    def __call__(self, **kwargs: object) -> None:
        if self.failures:
            self.failures -= 1
            raise RuntimeError("kitty's borders failed")
        group_visible = self.tab.group[-1].visible
        self.module.set_borders_rects(1, 1, BORDERS if group_visible else BORDERS_WITHOUT_THE_PANE)


@dataclass
class FakeWatchers:
    on_set_user_var: list[UserVarWatcher] = field(default_factory=list[UserVarWatcher])


class FakeWindow:
    def __init__(self, window_id: int, tab: FakeTab) -> None:
        self.id = window_id
        self.geometry: WindowGeometry = Geometry(0, 0, 0, 0, 0, 0)
        self.show_title_bar = True
        self.os_window_id = 1
        self.tab_id = 1
        self.destroyed = False
        self.watchers = FakeWatchers()
        self.actions_on_close: list[Callable[[KittyWindow], None]] = []
        self.tab = tab
        self.tabref: Callable[[], FakeTab | None] = lambda: self.tab
        self.visible = True
        """kitty's layout flag (Window.is_visible_in_layout)."""
        self.rendered = True
        """kitty's C-side flag: whether the window is drawn."""
        self.refreshes = 0
        self.screen: WindowGeometry = self.geometry
        """What kitty would render: the geometry the last set_geometry got."""

    def set_geometry(self, new_geometry: WindowGeometry) -> None:
        self.screen = self.geometry = new_geometry

    def set_visible_in_layout(self, val: bool) -> None:
        """As kitty's (window.py:1118): a change sets both flags, and refreshes the window it shows."""
        if val is not self.visible:
            self.visible = self.rendered = val
            if val:
                self.refresh()

    def refresh(self) -> None:
        assert not self.destroyed, "refreshed a destroyed window"
        self.refreshes += 1

    def set_user_var(self, key: str, value: str) -> None:
        for watcher in self.watchers.on_set_user_var:
            watcher(None, self, {"key": key, "value": value})

    def close(self) -> None:
        for action in self.actions_on_close:
            action(self)


class FakeTab:
    def __init__(self, borders_module: FakeBordersModule) -> None:
        self.os_window_id = 1
        self.windows = object()
        self.current_layout = FakeLayout(AREA)
        self.borders = FakeBorders(borders_module, self)
        self.group: list[FakeWindow] = []
        self.layouts = 0
        self.group_visible = True

    def relayout(self) -> None:
        self.layouts += 1
        for window in self.group:
            window.set_visible_in_layout(self.group_visible and window is self.group[-1])
        for window in self.group:
            window.set_geometry(SLOT)
        self.borders(all_windows=self.windows, draw_window_borders=True)


@dataclass
class FakeBoss:
    window_id_map: dict[int, FakeWindow]
    errors: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    closing: list[KittyWindow] = field(default_factory=list[KittyWindow])
    """Windows marked for close, in order."""

    def show_error(self, title: str, msg: str) -> None:
        self.errors.append((title, msg))

    def mark_window_for_close(self, q: KittyWindow) -> None:
        self.closing.append(q)


class Kitty:
    """A kitty with one tab holding the pane, and internals that launch the overlay into the pane's group."""

    def __init__(self) -> None:
        self.borders_module = FakeBordersModule()
        self.tab = FakeTab(self.borders_module)
        self.pane = FakeWindow(PANE_ID, self.tab)
        self.tab.group.append(self.pane)
        self.tab.relayout()
        self.boss = FakeBoss({PANE_ID: self.pane, OTHER_PANE_ID: FakeWindow(OTHER_PANE_ID, self.tab)})
        self.launched: list[Sequence[str]] = []
        self.pending: list[Callable[[], None]] = []
        """Callbacks the float left for a later tick of kitty's main loop."""
        self.cell = CELL
        self.internals = KittyInternals(
            self._launch, _window_geometry, lambda _os_window_id: self.cell, self.borders_module, _render, self.later
        )

    def _launch(self, boss: object, args: Sequence[str], tab: object) -> FakeWindow:
        self.launched.append(args)
        overlay = FakeWindow(OVERLAY_ID, self.tab)
        self.boss.window_id_map[OVERLAY_ID] = overlay
        self.tab.group.append(overlay)
        self.tab.relayout()
        return overlay

    def later(self, callback: Callable[[], None]) -> None:
        self.pending.append(callback)

    def tick(self) -> None:
        """Run what the float left for later."""
        while self.pending:
            self.pending.pop(0)()

    def open(self, argv: Sequence[str] = ("stub", "--flag"), over: int = PANE_ID) -> KittyWindow | None:
        return open_float(self.boss, over, argv, self.internals, ERROR_TITLE)

    def open_overlay(self) -> FakeWindow:
        overlay = self.open()
        assert overlay is not None
        return self.boss.window_id_map[OVERLAY_ID]

    def close(self, overlay: FakeWindow) -> None:
        """Close the overlay as kitty does: its close actions, then the tab laid out without it."""
        overlay.close()
        self.tab.group.remove(overlay)
        self.tab.relayout()

    def last_borders(self) -> list[BorderRect]:
        return self.borders_module.sent[-1]


def _window_geometry(rect: Rect, size: BoxSize) -> Geometry:
    return Geometry(*rect, size.columns, size.lines)


def _render(window: KittyWindow, visible: bool) -> None:
    assert isinstance(window, FakeWindow)
    window.rendered = visible


def _box_at_bottom_right(columns: int, lines: int, area: Rect = AREA) -> Geometry:
    right, bottom = area.right - MARGIN_CELLS * CELL.width, area.bottom - MARGIN_CELLS * CELL.height
    return Geometry(right - columns * CELL.width, bottom - lines * CELL.height, right, bottom, columns, lines)


class HiddenUntilRequestTest(unittest.TestCase):
    def test_launches_an_overlay_over_the_pane_with_the_largest_box_in_its_environment(self) -> None:
        kitty = Kitty()
        kitty.open(["kitten", "which_key.py"])
        (args,) = kitty.launched
        self.assertEqual(
            list(args),
            [
                "--type=overlay",
                "--cwd=current",
                f"--next-to=id:{PANE_ID}",
                f"--env={AREA_ENV}=78x28",
                "kitten",
                "which_key.py",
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


class BoxTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty = Kitty()
        self.overlay = self.kitty.open_overlay()
        self.overlay.set_user_var(BOX_VAR, "30x10")

    def test_a_request_shows_the_overlay_as_the_box_and_keeps_its_slot_for_kitty(self) -> None:
        self.assertTrue(self.overlay.rendered)
        self.assertEqual(self.overlay.refreshes, 1)
        self.assertEqual(self.overlay.screen, _box_at_bottom_right(30, 10))
        self.assertEqual(self.overlay.geometry, SLOT)
        self.assertFalse(self.overlay.show_title_bar)
        self.assertTrue(self.kitty.pane.rendered)
        self.assertEqual(self.kitty.pane.screen, SLOT)

    def test_a_new_request_resizes_the_box_and_a_repeated_one_lays_nothing_out(self) -> None:
        self.overlay.set_user_var(BOX_VAR, "50x20")
        self.assertEqual(self.overlay.screen, _box_at_bottom_right(50, 20))
        layouts = self.kitty.tab.layouts
        self.overlay.set_user_var(BOX_VAR, "50x20")
        self.assertEqual(self.kitty.tab.layouts, layouts)

    def test_a_request_bigger_than_the_tab_area_is_clamped(self) -> None:
        self.overlay.set_user_var(BOX_VAR, "500x500")
        self.assertEqual(self.overlay.screen, _box_at_bottom_right(78, 28))

    def test_stays_anchored_when_the_tab_area_changes(self) -> None:
        smaller = Rect(0, 0, 60 * 10, 20 * 20)
        self.kitty.tab.current_layout.area = smaller
        self.kitty.tab.relayout()
        self.assertEqual(self.overlay.screen, _box_at_bottom_right(30, 10, smaller))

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

        overlay.close()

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

    def test_closes_leave_the_tab_as_kitty_had_it_whatever_their_order(self) -> None:
        # Leader in A, focus B, leader again (closing A's float), back to A and Esc, then B's leader again.
        kitty = Kitty()
        tab_before = dict(vars(kitty.tab))
        overlay = kitty.open_overlay()
        kitty.open(over=OTHER_PANE_ID)
        kitty.open(over=OTHER_PANE_ID)  # pressed again before kitty closed it
        kitty.close(overlay)

        self.assertEqual(vars(kitty.tab), tab_before | {"layouts": kitty.tab.layouts})
        self.assertEqual(kitty.last_borders(), BORDERS)
        self.assertIsNotNone(kitty.open(over=OTHER_PANE_ID))  # the tab floats again once that one closed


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


class MissingInternalsTest(unittest.TestCase):
    def test_a_missing_boss_window_or_tab_internal_is_named_and_nothing_is_launched(self) -> None:
        cases: Mapping[str, Callable[[Kitty], None]] = {
            "boss.mark_window_for_close": lambda kitty: setattr(kitty, "boss", _BossWithoutClose(kitty.boss)),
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

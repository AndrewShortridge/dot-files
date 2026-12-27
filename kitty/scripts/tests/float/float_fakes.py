"""Fake kitty objects that lay a tab out the way kitty 0.51.1 does, for the float host and its launchers' tests.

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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from kitty_float.geometry import BorderRect, CellSize, Rect
from kitty_float.host import (
    MARGIN_CELLS,
    Kind,
    KittyInternals,
    KittyWindow,
    SendBorders,
    UserVarHandler,
    UserVarWatcher,
    WindowGeometry,
    claim,
    open_float,
)
from kitty_float.protocol import BoxSize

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


def box_at_bottom_right(columns: int, lines: int, area: Rect = AREA) -> Geometry:
    """Where the float host shows a `columns` x `lines` box anchored bottom-right in `area`."""
    right, bottom = area.right - MARGIN_CELLS * CELL.width, area.bottom - MARGIN_CELLS * CELL.height
    return Geometry(right - columns * CELL.width, bottom - lines * CELL.height, right, bottom, columns, lines)


def box_at_top_centre(columns: int, lines: int, area: Rect = AREA) -> Geometry:
    """Where the float host shows a `columns` x `lines` box anchored top-centre in `area`."""
    spare = (area.right - area.left) // CELL.width - columns
    left, top = area.left + spare // 2 * CELL.width, area.top + MARGIN_CELLS * CELL.height
    return Geometry(left, top, left + columns * CELL.width, top + lines * CELL.height, columns, lines)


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
    on_close: list[Callable[[object, object, object], None]] = field(
        default_factory=list[Callable[[object, object, object], None]]
    )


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
        self.actions_on_focus_change: list[Callable[[object, bool], None]] = []
        self.is_focused = False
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

    def focus_changed(self, focused: bool) -> None:
        """As kitty's (window.py:1661-1671): nothing for a destroyed window or no change; otherwise each focus action,
        called while kitty iterates the list. A raising action fails the test, where kitty would only log it."""
        if self.destroyed or self.is_focused == focused:
            return
        self.is_focused = focused
        for action in self.actions_on_focus_change:
            action(self, focused)

    def destroy(self, close_event: Mapping[str, str] | None = None) -> None:
        """As kitty's (window.py:2306-2312): each close watcher, called while kitty iterates the list with
        `close_event` (by default kitty's for a close requested), then destroyed."""
        event = dict(close_event or {"reason": "window", "cause": "closed"})
        for watcher in self.watchers.on_close:
            watcher(None, self, event)
        self.destroyed = True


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
    handling: list[BaseException | None] = field(default_factory=list[BaseException | None])
    """The exception being handled as each error showed: kitty adds a traceback prompt while one is."""

    def show_error(self, title: str, msg: str) -> None:
        self.errors.append((title, msg))
        self.handling.append(sys.exc_info()[1])

    def mark_window_for_close(self, q: KittyWindow) -> None:
        self.closing.append(q)


@dataclass
class ActionRunningBoss(FakeBoss):
    """kitty's Boss as a float's run path uses it: the float's part, and running actions as a key map would."""

    ran: list[tuple[str, KittyWindow | None]] = field(default_factory=list[tuple[str, KittyWindow | None]])
    """The actions run, each with the window it ran against, in order."""
    consumed: bool = True
    """What `combine` answers: whether kitty ran something for the action."""
    failure: Exception | None = None
    """Raised by `combine`, when set."""
    kittens: dict[str, Callable[[KittyWindow], object]] = field(
        default_factory=dict[str, Callable[[KittyWindow], object]]
    )
    """No-UI kittens by the action that runs them: kitty runs one inside `combine`, against its window."""
    active_window_id: int | None = None
    """The window kitty runs an action given no window against (Boss.dispatch_action): the active window; None for
    none."""

    def combine(self, action_definition: str, window_for_dispatch: KittyWindow | None = None) -> bool:
        self.ran.append((action_definition, window_for_dispatch))
        if self.failure is not None:
            raise self.failure
        kitten = self.kittens.get(action_definition)
        window = window_for_dispatch
        if window is None and self.active_window_id is not None:
            window = self.window_id_map.get(self.active_window_id)
        if kitten is not None and window is not None:
            kitten(window)
        return self.consumed


@dataclass
class Ticks:
    """kitty's main loop: what is asked to run on a later tick, run when the test says."""

    pending: list[Callable[[], None]] = field(default_factory=list[Callable[[], None]])

    def later(self, callback: Callable[[], None]) -> None:
        self.pending.append(callback)

    def tick(self) -> None:
        """Run what is due on the next tick."""
        due, self.pending = self.pending, []
        for callback in due:
            callback()

    def drain(self) -> None:
        """Run ticks until nothing is pending."""
        while self.pending:
            self.tick()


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
        self.ticks = Ticks()
        """kitty's main loop, where the float leaves callbacks for a later tick."""
        self.cell = CELL
        self.internals = KittyInternals(
            self._launch,
            _window_geometry,
            lambda _os_window_id: self.cell,
            self.borders_module,
            _render,
            self.ticks.later,
        )

    def _launch(self, boss: object, args: Sequence[str], tab: object) -> FakeWindow:
        self.launched.append(args)
        overlay = FakeWindow(OVERLAY_ID, self.tab)
        self.boss.window_id_map[OVERLAY_ID] = overlay
        self.tab.group.append(overlay)
        self.tab.relayout()
        return overlay

    def tick(self) -> None:
        """Run what the float left for later, and what that leaves, until nothing is pending."""
        self.ticks.drain()

    def open(
        self,
        argv: Sequence[str] = ("stub", "--flag"),
        over: int = PANE_ID,
        on_user_var: UserVarHandler | None = None,
        *,
        gives_way_to_leader_chord: bool = True,
    ) -> KittyWindow | None:
        """claim then open_float over window `over`, its kind named by `argv`, giving way to the Leader chord as a
        Picker's kind does unless told otherwise; None when nothing may open. Reopened in another float's place, it
        opens the same way."""

        def reopen(window_id: int) -> None:
            self.open(argv, window_id, on_user_var, gives_way_to_leader_chord=gives_way_to_leader_chord)

        kind = Kind(" ".join(argv), reopen, gives_way_to_leader_chord=gives_way_to_leader_chord)
        claimed = claim(self.boss, over, kind, ERROR_TITLE)
        if claimed is None:
            return None
        return open_float(self.boss, claimed, argv, self.internals, ERROR_TITLE, on_user_var=on_user_var)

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

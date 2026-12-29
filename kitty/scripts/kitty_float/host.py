"""The float host: an overlay window that kitty lays out as a box over the tab area. In-process only.

kitty 0.51.1 has no floating windows. This module launches an ordinary overlay
over the active pane, then takes over its geometry and rendering through
kitty internals; it and spawn.py (a float's program started without forking
kitty) are the only modules that touch them:

- `Window.set_geometry` (window.py:1171) of the overlay is replaced: kitty still
  lays the overlay out in its pane's slot, but its screen gets the box,
  recomputed on every layout from the tab area (layout/base.py:772
  `tab_content_area`) and the cell size (`cell_size_for_window`), so it stays
  anchored when the OS window is resized. The Python-side `geometry` keeps the
  slot, so borders and blank rects stay the pane's.
- `Window.set_visible_in_layout` (window.py:1118) of the overlay and of the pane
  under it are replaced. kitty's own flag on the overlay keeps following its
  slot, since kitty reads a group's visibility off its top window
  (window_list.py:223) for borders and border room. Only the overlay's rendering,
  kitty's C-side flag (`update_window_visibility`, state.c:1504), waits for its
  program to ask for a box size; it is set after kitty's on every call, as
  kitty's method sets it too. The pane under the overlay renders with the slot.
- The program asks through a user var (protocol.py), read by a watcher in the
  overlay's `watchers.on_set_user_var` (window.py:1458-1470: kitty hands over the
  base64-decoded value as `data["value"]`). Every other user var its program
  sets goes to the launcher's handler, when it has one.
- A launcher-placed float (open_placed) skips the asking: its launcher fixes the
  box's size and anchor before launching, so the box shows on the first layout.
- `tab.borders` (tabs.py:284, borders.py) is wrapped: kitty draws rounded window
  outlines after the windows (child-monitor.c:1160), so an outline under the box
  would cross it. While the box shows, outlines it overlaps are sent to
  `set_borders_rects` square, drawn before the windows.
- The tab is marked as floating the overlay (FLOAT_MARK): one float per tab.
  Opening another in that tab closes the open one first, handing its window
  back at once (hand_back, below), so the patches on the tab always come off
  in the order they went on. Each float has a Kind: opening one of the same
  kind only closes it (its key toggles it); one of another kind then opens over
  the handed-back window in the same call (one Picker's key over another
  switches Pickers over the same Target window).
- A float's Kind also says whether it gives way to the Leader chord (a Picker
  does). Pressed in it, kitty's active window, the launcher's key closes it
  with nothing in its place, handing its window back at once (hand_back,
  below), and the chord takes its Target window and remembers its kind, which
  pressed_again names while the chord's leaf runs (leader_chord_target).
- A float closing to run something after it hands its window back at once
  (hand_back, ADR-0008): in one call it undoes every patch, makes the window
  under it kitty's active window again by moving it back to the top of its
  window group (Boss.set_active_window, a list reorder: tabs.py:1284-1287,
  window_list.py:618-628, with its focus change fired in that call,
  window_list.py:367-374), then marks the overlay for close. In that order:
  moved first, with the patches still on, the window stays undrawn until kitty
  removes the overlay. kitty later removes an overlay that is no longer the top
  of its group with no focus change (boss.py:1223-1228).
- Everything not undone by a hand back is undone in the overlay's
  `actions_on_close`, which kitty runs before it removes the window and lays
  the tab out again (boss.py:1190); undoing twice does nothing. The float
  closes its overlay when kitty moves it to another tab (detach_window), or
  when one of its callbacks fails; a failure is shown in kitty's error window.

When kitty lacks an internal this needs, or its shape changed, opening raises KittyInternalsMissing naming it.
"""

from __future__ import annotations

import importlib
import inspect
import traceback
from collections.abc import Callable, Generator, Mapping, MutableSequence, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from types import ModuleType
from typing import Final, Protocol, cast, runtime_checkable

from kitty_float.geometry import (
    Anchor,
    BorderRect,
    Bounds,
    Box,
    CellSize,
    Rect,
    largest_box,
    place_box,
    square_outlines_under,
)
from kitty_float.protocol import AREA_ENV, BOX_VAR, BoxSize, parse, value

MARGIN_CELLS: Final = 1
"""Cells kept free between the box and the right and bottom edges of the tab area."""
FLOAT_MARK: Final = "kitty_float"
"""The tab attribute holding the Float the tab floats, while it does."""
GAVE_WAY_MARK: Final = "kitty_float_gave_way"
"""The Target window attribute naming the kind of float that gave way over it, while the action picked in the float
that took its place runs (pressed_again)."""
_RELIED_ON_BY: Final = "kitty_float (scripts/kitty_float/host.py)"
"""What KittyInternalsMissing names as needing the internal, unless told otherwise."""


class WindowGeometry(Bounds, Protocol):
    """Mirrors kitty.types.WindowGeometry: a window's cell area in pixels and in cells."""

    @property
    def xnum(self) -> int: ...
    @property
    def ynum(self) -> int: ...


class Region(Protocol):
    """Mirrors kitty.fast_data_types.Region, an area of the OS window in pixels."""

    @property
    def left(self) -> int: ...
    @property
    def top(self) -> int: ...
    @property
    def width(self) -> int: ...
    @property
    def height(self) -> int: ...


class WindowList(Protocol):
    """kitty's window list of a tab, only handed back to its layout."""


class Layout(Protocol):
    def tab_content_area(self, all_windows: WindowList) -> Region: ...


SendBorders = Callable[[int, int, Sequence[BorderRect]], None]
"""kitty.fast_data_types.set_borders_rects(os_window_id, tab_id, rects), as kitty.borders calls it."""

AddTimer = Callable[[Callable[[int | None], None], float, bool], int]
"""kitty.fast_data_types.add_timer(callback(timer_id), interval_s, repeats) -> timer_id."""
Later = Callable[[Callable[[], None]], None]
"""Runs the callback on a later tick of kitty's main loop."""


class Borders(Protocol):
    """A tab's border painter (kitty.borders.Borders); kitty calls it with keyword arguments only."""

    def __call__(self, **kwargs: object) -> None: ...


class KittyTab(Protocol):
    @property
    def os_window_id(self) -> int: ...
    @property
    def windows(self) -> WindowList: ...
    @property
    def current_layout(self) -> Layout: ...
    @property
    def borders(self) -> Borders: ...
    def relayout(self) -> None: ...


UserVarWatcher = Callable[[object, object, Mapping[str, str | None]], None]
"""A kitty watcher: (boss, window, data); for user vars `data` is {"key": ..., "value": decoded value or None}."""

UserVarHandler = Callable[["KittyWindow", str, str | None], None]
"""A launcher's user var handler (open_float's on_user_var, Placement.on_user_var): (the overlay, the var's name,
its decoded value or None)."""


@dataclass(frozen=True, slots=True)
class Kind:
    """What a float is to the next one opened in its tab."""

    name: str
    """Floats of one name are one key's: opening one while one floats closes that one instead (the key toggles it)."""
    gives_way_to_leader_chord: bool
    """Whether the launcher's key pressed in it, kitty's active window, closes it, handing its Target window back,
    and the Leader chord takes that window (a Picker), or the chord targets the float's own window (a float that
    holds a terminal; none exists yet). Pressed in another window of its tab, it stays open either way."""


class Watchers(Protocol):
    @property
    def on_set_user_var(self) -> MutableSequence[UserVarWatcher]: ...


class KittyWindow(Protocol):
    geometry: WindowGeometry
    show_title_bar: bool

    @property
    def id(self) -> int: ...
    @property
    def os_window_id(self) -> int: ...
    @property
    def tab_id(self) -> int: ...
    @property
    def destroyed(self) -> bool: ...
    @property
    def watchers(self) -> Watchers: ...
    @property
    def actions_on_close(self) -> MutableSequence[Callable[[KittyWindow], None]]: ...
    @property
    def tabref(self) -> Callable[[], KittyTab | None]: ...
    def set_geometry(self, new_geometry: WindowGeometry) -> None: ...
    def set_visible_in_layout(self, val: bool) -> None: ...
    def refresh(self) -> None: ...


class FloatBoss(Protocol):
    """The part of kitty's Boss the float uses."""

    @property
    def window_id_map(self) -> Mapping[int, KittyWindow]: ...
    def show_error(self, title: str, msg: str) -> None: ...
    def mark_window_for_close(self, q: KittyWindow) -> None: ...


class BordersModule(Protocol):
    """kitty.borders, whose module-level `set_borders_rects` is swapped while the tab's borders are computed."""

    set_borders_rects: SendBorders


@dataclass(frozen=True, slots=True)
class KittyInternals:
    """The module-level kitty internals the float needs (load_internals); everything else is read off kitty's objects."""

    launch: Callable[[FloatBoss, Sequence[str], KittyTab], KittyWindow | None]
    """Launch a window from `launch` command-line arguments into the tab."""
    window_geometry: Callable[[Rect, BoxSize], WindowGeometry]
    cell_size: Callable[[int], CellSize]
    """The cell size in the OS window with this id."""
    borders_module: BordersModule
    render: Callable[[KittyWindow, bool], None]
    """Set whether kitty renders the window, leaving its layout visibility alone."""
    later: Later
    """Run the callback on a later tick of kitty's main loop, outside any layout."""


class KittyInternalsMissing(RuntimeError):
    """kitty lacks an internal the float relies on, or its shape changed (a kitty upgrade moved it)."""

    def __init__(self, name: str, relied_on_by: str = _RELIED_ON_BY) -> None:
        super().__init__(f"kitty has no `{name}`, which {relied_on_by} relies on")


def failure_report(error: Exception) -> str:
    """What kitty's error window shows for `error`, called inside its `except`: a missing kitty internal as its message,
    anything else as its traceback."""
    return str(error) if isinstance(error, KittyInternalsMissing) else traceback.format_exc()


_BOSS_INTERNALS: Final = (
    "window_id_map",
    "show_error",
    "mark_window_for_close",
    "active_window",
    "set_active_window",
)
_WINDOW_INTERNALS: Final = (
    "id",
    "geometry",
    "show_title_bar",
    "os_window_id",
    "tab_id",
    "destroyed",
    "watchers.on_set_user_var",
    "actions_on_close",
    "tabref",
    "set_geometry",
    "set_visible_in_layout",
    "refresh",
)
_TAB_INTERNALS: Final = ("os_window_id", "windows", "current_layout.tab_content_area", "borders", "relayout")
_GEOMETRY_FIELDS: Final = ("left", "top", "right", "bottom", "xnum", "ynum")
"""kitty.types.WindowGeometry's leading fields, in the order window_geometry passes them."""
_BORDER_FIELDS: Final = ("render", "radius")
"""The kitty.borders.Border fields square_outlines_under replaces."""


class _LaunchSpec(Protocol):
    """Mirrors kitty.launch.LaunchSpec, parsed `launch` arguments."""

    @property
    def opts(self) -> object: ...
    @property
    def args(self) -> list[str]: ...


def load_internals() -> KittyInternals:
    """The module-level internals from the running kitty; raises KittyInternalsMissing naming the first one missing."""
    launch_module = kitty_module("kitty.launch")
    launch = cast("Callable[..., object]", kitty_attribute(launch_module, "launch"))
    parse_launch_args = cast("Callable[[list[str]], _LaunchSpec]", kitty_attribute(launch_module, "parse_launch_args"))
    geometry = cast("Callable[..., object]", kitty_attribute(kitty_module("kitty.types"), "WindowGeometry"))
    require_fields("kitty.types.WindowGeometry", _fields(geometry)[: len(_GEOMETRY_FIELDS)], _GEOMETRY_FIELDS)
    fast_data_types = kitty_module("kitty.fast_data_types")
    cell_size_for_window = cast(
        "Callable[[int], tuple[int, int]]", kitty_attribute(fast_data_types, "cell_size_for_window")
    )
    update_window_visibility = cast(
        "Callable[[int, int, int, bool], None]", kitty_attribute(fast_data_types, "update_window_visibility")
    )
    add_timer = cast("AddTimer", kitty_attribute(fast_data_types, "add_timer"))
    borders_module = kitty_module("kitty.borders")
    kitty_attribute(borders_module, "set_borders_rects")
    border = kitty_attribute(borders_module, "Border")
    require_fields("kitty.borders.Border", tuple(f for f in _BORDER_FIELDS if f in _fields(border)), _BORDER_FIELDS)
    layout = cast("type", kitty_attribute(kitty_module("kitty.layout.base"), "Layout"))
    tab_content_area = kitty_attribute(layout, "tab_content_area")
    require_fields("kitty.layout.base.Layout.tab_content_area", parameters(tab_content_area), ("self", "all_windows"))

    def launch_window(boss: FloatBoss, args: Sequence[str], tab: KittyTab) -> KittyWindow | None:
        spec = parse_launch_args(list(args))
        return cast("KittyWindow | None", launch(boss, spec.opts, spec.args, target_tab=tab))

    def window_geometry(rect: Rect, size: BoxSize) -> WindowGeometry:
        return cast("WindowGeometry", geometry(*rect, size.columns, size.lines))

    def cell_size(os_window_id: int) -> CellSize:
        return CellSize(*cell_size_for_window(os_window_id))

    def render(window: KittyWindow, visible: bool) -> None:
        update_window_visibility(window.os_window_id, window.tab_id, window.id, visible)

    return KittyInternals(
        launch_window, window_geometry, cell_size, cast("BordersModule", borders_module), render, later_by(add_timer)
    )


def later_by(add_timer: AddTimer) -> Later:
    """Running a callback on kitty's next main-loop tick through kitty's `add_timer`."""

    def later(callback: Callable[[], None]) -> None:
        add_timer(lambda _timer_id: callback(), 0, False)

    return later


def open_float(
    boss: FloatBoss,
    claimed: Claim,
    argv: Sequence[str],
    internals: KittyInternals,
    error_title: str,
    *,
    on_user_var: UserVarHandler | None = None,
) -> KittyWindow:
    """Open `argv` in an overlay over the window `claimed` for it, floating as a box once its program asks for a size;
    the overlay.

    The overlay starts at the pane's size, hidden, with the largest box it can get in its environment (AREA_ENV).
    `argv` as `_launch_args` takes it.
    Every user var its program sets besides the size goes to `on_user_var`, while the float is open; without one,
    they are dropped.
    A later failure of the float, `on_user_var`'s included, closes it and shows in kitty's error window under
    `error_title`. claim raises KittyInternalsMissing, before anything launches, when kitty's objects lack what the
    float patches.
    """
    pane, tab = claimed.pane, claimed.tab
    largest = largest_box(tab_area(tab), internals.cell_size(tab.os_window_id), MARGIN_CELLS)
    overlay = _launch(internals, boss, _launch_args(pane.id, argv, f"--env={AREA_ENV}={value(largest)}"), tab)
    Float(_Kitty(boss, internals, error_title, claimed.kind, on_user_var), overlay, pane, tab).install()
    return overlay


@dataclass(frozen=True, slots=True)
class Placement:
    """A float its launcher places: a size fixed for the whole open, where it sits, and who hears its program."""

    size: Callable[[BoxSize], BoxSize]
    """The box's size for the tab area's size in cells; the host shrinks it to fit the area."""
    anchor: Anchor
    on_user_var: UserVarHandler
    """Called with each user var the program sets; a failure closes the float."""
    error_title: str
    """The title of kitty's error window for a failure of the float."""


def open_placed(
    boss: FloatBoss, claimed: Claim, argv: Sequence[str], placement: Placement, internals: KittyInternals
) -> KittyWindow:
    """Open `argv` in an overlay over the window `claimed` for it, shown at once as the box `placement` sizes; the
    overlay.

    `argv` as `_launch_args` takes it.

    The box keeps its size while it is open (size requests are ignored) and is placed at its anchor on every
    layout, shrunk to fit the tab area. Failures and KittyInternalsMissing as in open_float.
    """
    pane, tab = claimed.pane, claimed.tab
    size = placement.size(largest_box(tab_area(tab), internals.cell_size(tab.os_window_id), 0))
    overlay = _launch(internals, boss, _launch_args(pane.id, argv), tab)
    kitty = _Kitty(boss, internals, placement.error_title, claimed.kind, placement.on_user_var)
    Float(kitty, overlay, pane, tab, placement, size).install()
    return overlay


@dataclass(frozen=True, slots=True)
class Claim:
    """A window a float of `kind` may open over now, and its tab (claim)."""

    pane: KittyWindow
    tab: KittyTab
    kind: Kind


@runtime_checkable
class _HandingOver(Protocol):
    """The Float a tab floats (FLOAT_MARK), maybe made by another copy of this module: kitten_loading imports one per
    kitten, so an isinstance check against this copy's Float would miss it. A Float made by a copy from before the
    switch at once lacks this (claim then asks its give_way_to_leader_chord)."""

    def hand_over(self) -> tuple[int, str]: ...


@runtime_checkable
class _HandingBack(Protocol):
    """The Float a tab floats, when its copy of this module hands back (hand_back). A Float made by an older copy
    lacks this: its overlay is only marked for close, as it was then."""

    def hand_back(self, overlay: object) -> bool: ...


@runtime_checkable
class _Demoting(Protocol):
    """kitty's Boss as a hand back demotes a float (Boss.active_window, Boss.set_active_window), which claim checks
    kitty has (_BOSS_INTERNALS). Kept out of FloatBoss, so a Boss type that only opens floats need not name them."""

    @property
    def active_window(self) -> object: ...
    def set_active_window(self, window: KittyWindow) -> object: ...


def _floating_over(window: KittyWindow) -> object | None:
    """The Float, maybe made by another copy of this module, that the tab of `window` floats; None for none or no
    tab."""
    tab = window.tabref()
    return None if tab is None else vars(tab).get(FLOAT_MARK)


def hand_back(boss: FloatBoss, overlay: KittyWindow) -> None:
    """Close the float `overlay` to run something after it, the window under it handed back at once (ADR-0008): the
    float's patches undone, that window kitty's active window again and drawn, in this call, then the overlay marked
    for close (Float.hand_back). An overlay its tab no longer floats (its float failed, or kitty moved it to another
    tab) is only marked for close."""
    floating = _floating_over(overlay)
    if isinstance(floating, _HandingBack) and floating.hand_back(overlay):
        return
    boss.mark_window_for_close(overlay)


@runtime_checkable
class _GivingWayToLeaderChord(Protocol):
    """The Float a tab floats, when its copy of this module knows the Leader chord. Kept apart from _HandingOver: a
    Float made by an older copy lacks this, and a tab must keep one float all the same."""

    def give_way_to_leader_chord(self) -> tuple[int, str] | None: ...


@dataclass(frozen=True, slots=True)
class LeaderChordTarget:
    """Where a Leader chord pressed in a window goes (leader_chord_target)."""

    window_id: int
    """The chord's Target window."""
    replaced: str | None
    """The kind of the float that gave way to the chord; None when none did."""


def leader_chord_target(boss: FloatBoss, window_id: int, relied_on_by: str) -> LeaderChordTarget:
    """The Target window of a Leader chord whose key was pressed in window `window_id`, the window kitty handed.

    When that window's tab floats a float whose kind gives way to the Leader chord (a Picker) and whose overlay is
    kitty's active window, that float closes with nothing in its place, its Target window handed back in this call
    (Float.give_way_to_leader_chord): kitty's active window again, drawn, the tab floating nothing. The chord takes
    that window and the float's kind. Otherwise (no float, a kind that does not give way, a float the key was not
    pressed in, a float made by a copy of this module from before the Leader chord) the chord targets `window_id`.
    Raises KittyInternalsMissing, for `relied_on_by`, before closing anything when kitty's objects lack what this
    reads.
    """
    require_attributes(boss, "Boss", ("window_id_map", "mark_window_for_close"), relied_on_by)
    window = boss.window_id_map.get(window_id)
    if window is None:  # no window had focus (id 0), or it closed
        return LeaderChordTarget(window_id, None)
    require_attributes(window, "Window", ("tabref",), relied_on_by)
    floating = _floating_over(window)
    if isinstance(floating, _GivingWayToLeaderChord):
        gave_way = floating.give_way_to_leader_chord()
        if gave_way is not None:
            return LeaderChordTarget(*gave_way)
    return LeaderChordTarget(window_id, None)


def claim(boss: FloatBoss, window_id: int, kind: Kind, error_title: str) -> Claim | None:
    """Window `window_id` and its tab, for a float of `kind` to open over now; None when nothing may open.

    When the tab floats an overlay, that one closes first, handing its Target window back at once (Float.hand_over).
    Of another kind (a switch), the claim is that Target window and its tab, for the float of `kind` to open over in
    this call; that window closed meanwhile shows in kitty's error window under `error_title`, and nothing opens. Of
    `kind` (its key pressed again, a toggle), nothing opens. When the window names `kind` as the one that gave way to
    the float whose picked action runs now (pressed_again), that key was pressed again: nothing opens.
    Decides before anything is built for the float, so a toggle costs no open.
    Raises KittyInternalsMissing when kitty's objects lack what the float patches.
    """
    pane, tab = _pane_and_tab(boss, window_id)
    floating = vars(tab).get(FLOAT_MARK)
    if floating is not None:
        return _switch(boss, _hand_over(floating, tab, kind.name), kind, error_title)
    if vars(pane).get(GAVE_WAY_MARK) == kind.name:
        return None
    return Claim(pane, tab, kind)


def _hand_over(floating: object, tab: KittyTab, kind_name: str) -> int | None:
    """Close `floating`, the Float `tab` floats, for a float of the kind named `kind_name`, its Target window handed back
    at once: that window's id for a float of another kind to open over in this call; None when nothing opens (the
    same kind: its key toggles it).

    A Float made by a copy of this module from before the switch at once (no hand_over) is asked through its
    give_way_to_leader_chord: a switch only when that handed its window back, the tab floating nothing in this call
    (a copy from before zero-wait issue 03 only marks its overlay for close, and the new float's patches must not go
    on under its own). Otherwise it stays as its copy left it and nothing opens: transient, while a float opened
    before an update of this module still floats in a running kitty."""
    if isinstance(floating, _HandingOver):
        handed = floating.hand_over()
    elif isinstance(floating, _GivingWayToLeaderChord):
        handed = floating.give_way_to_leader_chord()
        if vars(tab).get(FLOAT_MARK) is floating:
            return None
    else:
        return None
    return None if handed is None or handed[1] == kind_name else handed[0]


def _switch(boss: FloatBoss, target_id: int | None, kind: Kind, error_title: str) -> Claim | None:
    """The claim for a float of `kind` over window `target_id`, which a float closing for it handed back; None when
    nothing opens (no window, or one kitty closed: shown under `error_title`)."""
    if target_id is None:
        return None
    if target_id not in boss.window_id_map:
        boss.show_error(error_title, f"The window (id {target_id}) closed before the float could open over it.")
        return None
    pane, tab = _pane_and_tab(boss, target_id)
    return Claim(pane, tab, kind)


def claim_unfloated(boss: FloatBoss, window_id: int, kind: Kind) -> Claim | None:
    """Window `window_id` and its tab, for a float of `kind` to open over now; None while the tab floats anything,
    whichever copy of this module made it, which stays open: a float that opens only when nothing floats (the
    Which-key popup), never in another's place.
    Raises KittyInternalsMissing when kitty's objects lack what the float patches."""
    pane, tab = _pane_and_tab(boss, window_id)
    if vars(tab).get(FLOAT_MARK) is not None:
        return None
    return Claim(pane, tab, kind)


def _pane_and_tab(boss: FloatBoss, window_id: int) -> tuple[KittyWindow, KittyTab]:
    """Window `window_id` and its tab, once both are known to have what the float patches (KittyInternalsMissing)."""
    require_attributes(boss, "boss", _BOSS_INTERNALS)
    pane = boss.window_id_map[window_id]
    require_attributes(pane, "window", _WINDOW_INTERNALS)
    tab = pane.tabref()
    assert tab is not None, f"window {window_id} is in no tab"
    require_attributes(tab, "tab", _TAB_INTERNALS)
    return pane, tab


@contextmanager
def pressed_again(window: KittyWindow, replaced: str | None) -> Generator[None]:
    """While entered, a float of the kind named `replaced` opens nothing over `window` (claim): a Leader chord's leaf
    runs inside it when a float of that kind gave way to the chord (leader_chord_target), so that float's key, run as
    the leaf, only closes it. None: nothing gave way, and this does nothing."""
    if replaced is None:
        yield
        return
    patches = _Patches()
    patches.set(window, GAVE_WAY_MARK, replaced)
    try:
        yield
    finally:
        patches.undo()


def _launch(internals: KittyInternals, boss: FloatBoss, args: Sequence[str], tab: KittyTab) -> KittyWindow:
    overlay = internals.launch(boss, args, tab)
    if overlay is None:
        raise RuntimeError(f"kitty launched no overlay: {list(args)}")
    return overlay


def tab_area(tab: KittyTab) -> Rect:
    """The tab's area for windows, in pixels: the OS window less the tab bar and the docks."""
    area = tab.current_layout.tab_content_area(tab.windows)
    return Rect(area.left, area.top, area.left + area.width, area.top + area.height)


@dataclass(frozen=True, slots=True)
class _Kitty:
    """What a float calls beyond the windows and the tab it patches: kitty, and what its launcher gave it."""

    boss: FloatBoss
    internals: KittyInternals
    error_title: str
    kind: Kind
    on_user_var: UserVarHandler | None
    """Called with each user var the program sets besides its size; None drops them."""


class Float:
    """One overlay floating over its tab: the patches that make kitty lay it out as the box, and their undoing."""

    def __init__(
        self,
        kitty: _Kitty,
        overlay: KittyWindow,
        pane: KittyWindow,
        tab: KittyTab,
        placement: Placement | None = None,
        requested: BoxSize | None = None,
    ) -> None:
        self._kitty = kitty
        self._overlay = overlay
        self._pane = pane
        self._tab = tab
        self._placement = placement
        """Set when the launcher places the float: its size is fixed, and it sits at the placement's anchor."""
        self._requested = requested
        self._box: Box | None = None
        self._rendered = False
        self._closing = False
        self._patches = _Patches()
        # Bound before patching, so these stay kitty's own.
        self._set_overlay_geometry = overlay.set_geometry
        self._show_overlay = overlay.set_visible_in_layout
        self._show_pane = pane.set_visible_in_layout
        self._draw_tab_borders = tab.borders

    @property
    def box(self) -> Box | None:
        """Where kitty shows the box, as of the last layout; None while it is hidden."""
        return self._box if self._rendered else None

    def install(self) -> None:
        """Take over the overlay's layout until it closes, and lay the tab out with it."""
        self._patches.set(self._tab, FLOAT_MARK, self)
        self._patches.set(self._overlay, "set_geometry", self._lay_out)
        self._patches.set(self._overlay, "set_visible_in_layout", self._set_visible)
        self._patches.set(self._pane, "set_visible_in_layout", _ignore_layout_visibility)
        self._patches.set(self._tab, "borders", self._draw_borders)
        self._overlay.watchers.on_set_user_var.append(self._on_user_var)
        self._overlay.actions_on_close.append(self._on_close)
        self._tab.relayout()

    def hand_over(self) -> tuple[int, str]:
        """Close for a float opening in the tab or for the Leader chord, handing the window under it back at once
        (hand_back): that window's id and this float's kind's name, plain values whichever copy of this module made
        it."""
        _ = self.hand_back(self._overlay)
        return self._pane.id, self._kitty.kind.name

    def hand_back(self, overlay: object) -> bool:
        """Close to run something after this float, the window under it handed back at once (hand_back), when
        `overlay` is this float's; whether it was.

        Undoes every patch first, then moves the window back to the top of its group, then marks the overlay for
        close: moved with the patches still on, the window would stay undrawn until kitty removes the overlay. The
        window is moved only while the overlay is kitty's active window and the window is still open: in a background
        tab, kitty's reorder would hand a hidden window a focus gain, and kitty's own removal later moves nothing
        there either. `for_keep_focus` is left off: for a window of the overlay's own group it changes nothing, and
        it matches kitty's group history against a window id (window_list.py:679-682)."""
        if overlay is not self._overlay:
            return False
        self._release()
        boss = self._demoting_boss()
        if boss is not None and self._pane.id in self._kitty.boss.window_id_map:
            _ = boss.set_active_window(self._pane)
        self._close()
        return True

    def _demoting_boss(self) -> _Demoting | None:
        """kitty's Boss while this float's overlay is kitty's active window; None otherwise. claim checked kitty has
        active_window and set_active_window (_BOSS_INTERNALS): the isinstance only narrows the type."""
        boss = self._kitty.boss
        return boss if isinstance(boss, _Demoting) and boss.active_window is self._overlay else None

    def give_way_to_leader_chord(self) -> tuple[int, str] | None:
        """Close for a Leader chord pressed in this float, with nothing in its place, handing its Target window back
        at once (hand_over): its Target window's id and its kind's name.

        None, left open, when its kind does not give way, or when its overlay is not kitty's active window: the
        Leader key was then pressed in another window of the tab, which the chord targets, so the popup of an ended
        chord, still closing, never draws a new chord back to its old Target window."""
        if not (self._kitty.kind.gives_way_to_leader_chord and self._demoting_boss() is not None):
            return None
        return self.hand_over()

    # -- kitty's callbacks: each failure closes the float -------------------------------------------------------

    def _on_user_var(self, _boss: object, _window: object, data: Mapping[str, str | None]) -> None:
        try:
            self._take_request(data)
        except Exception:  # kitty's call_watchers would only print it
            self._fail()

    def _lay_out(self, slot: WindowGeometry) -> None:
        """The overlay's set_geometry."""
        try:
            self._place(slot)
        except Exception:  # kitty is laying the tab out: finish that as kitty alone would
            self._fail()
            self._set_overlay_geometry(slot)

    def _set_visible(self, visible: bool) -> None:
        """The overlay's set_visible_in_layout."""
        try:
            self._show(visible)
        except Exception:  # kitty is laying the tab out: finish that as kitty alone would
            self._fail()
            self._show_overlay(visible)

    def _draw_borders(self, **kwargs: object) -> None:
        """The tab's borders."""
        try:
            self._draw_borders_under_box(kwargs)
        except Exception:  # kitty is laying the tab out: finish that as kitty alone would
            self._fail()
            self._draw_tab_borders(**kwargs)

    def _on_close(self, _overlay: KittyWindow) -> None:
        self._release()

    # -- the float ---------------------------------------------------------------------------------------------

    def _take_request(self, data: Mapping[str, str | None]) -> None:
        key, text = data.get("key"), data.get("value")
        if key is None or self._closing:
            return
        if key != BOX_VAR:
            if self._kitty.on_user_var is not None:
                self._kitty.on_user_var(self._overlay, key, text)
            return
        size = parse(text) if self._placement is None and text is not None else None
        if size is not None and size != self._requested:
            self._requested = size
            self._tab.relayout()

    def _place(self, slot: WindowGeometry) -> None:
        """Its slot until there is a size (asked for, or placed by the launcher), then the box in the tab area."""
        self._close_if_moved()
        if self._requested is None or self._closing:
            self._box = None
            self._set_overlay_geometry(slot)
            return
        self._box = box = place_box(
            tab_area(self._tab),
            self._kitty.internals.cell_size(self._tab.os_window_id),
            self._requested,
            MARGIN_CELLS,
            Anchor.BOTTOM_RIGHT if self._placement is None else self._placement.anchor,
        )
        self._overlay.show_title_bar = False
        self._set_overlay_geometry(self._kitty.internals.window_geometry(box.rect, box.size))
        self._overlay.geometry = slot

    def _show(self, visible: bool) -> None:
        """kitty's flag follows the slot; the overlay renders once it has a box, the pane under it with the slot."""
        self._close_if_moved()
        if not self._pane.destroyed:
            self._show_pane(visible)
        self._show_overlay(visible)
        rendered = visible and self._requested is not None and not self._closing
        self._kitty.internals.render(self._overlay, rendered)
        if rendered and not self._rendered:
            self._overlay.refresh()
        self._rendered = rendered

    def _draw_borders_under_box(self, kwargs: Mapping[str, object]) -> None:
        """kitty's borders, with the outlines under the box square while it shows."""
        box = self.box
        if box is None:
            self._draw_tab_borders(**kwargs)
            return
        module = self._kitty.internals.borders_module
        send = module.set_borders_rects

        def send_squared(os_window_id: int, tab_id: int, rects: Sequence[BorderRect]) -> None:
            send(os_window_id, tab_id, square_outlines_under(rects, box.rect))

        module.set_borders_rects = send_squared
        try:
            self._draw_tab_borders(**kwargs)
        finally:
            module.set_borders_rects = send

    def _close_if_moved(self) -> None:
        """Close once kitty moves the overlay to another tab (detach_window): the patches hold this one."""
        if not self._closing and self._overlay.tabref() is not self._tab:
            self._close()

    def _close(self) -> None:
        """Hide the box and have kitty close the overlay, which runs _on_close."""
        self._closing = True
        self._kitty.boss.mark_window_for_close(self._overlay)

    def _fail(self) -> None:
        """Undo everything, close the overlay, and show the failure once kitty is done with the current layout."""
        report = traceback.format_exc()
        self._release()
        self._close()
        kitty = self._kitty
        kitty.internals.later(lambda: kitty.boss.show_error(kitty.error_title, report))

    def _release(self) -> None:
        """Undo every patch, the overlay hidden first so it never shows at its slot; again is a no-op."""
        self._kitty.internals.render(self._overlay, False)
        self._rendered = False
        self._patches.undo()
        watchers = self._overlay.watchers.on_set_user_var
        if self._on_user_var in watchers:
            watchers.remove(self._on_user_var)


class _Patches:
    """Instance attributes set over kitty's, each undone exactly: the old instance attribute back, or none."""

    def __init__(self) -> None:
        self._undo: list[Callable[[], None]] = []

    def set(self, owner: object, name: str, replacement: object) -> None:
        own = vars(owner)
        if name in own:
            old: object = own[name]
            self._undo.append(lambda: setattr(owner, name, old))
        else:
            self._undo.append(lambda: delattr(owner, name))
        setattr(owner, name, replacement)

    def undo(self) -> None:
        while self._undo:
            self._undo.pop()()


def _ignore_layout_visibility(_visible: bool) -> None:
    """The pane's set_visible_in_layout while floated over: the overlay sets the pane's visibility with its own."""


def _launch_args(window_id: int, argv: Sequence[str], *own: str) -> list[str]:
    """kitty's `launch` arguments for an overlay over window `window_id` running `argv`, the float host's own options
    `own` after the overlay's. No directory: kitty's `--cwd=current` scans /proc for the Target window's and rewrites
    the command into `kitten ssh` over a `kitten ssh` pane, and the no-fork launch never applies it anyway. `argv` may
    start with its caller's own `launch` options (the Pickers' `--color=…`), which kitty reads after these, before
    the command."""
    return ["--type=overlay", f"--next-to=id:{window_id}", *own, *argv]


def require_attributes(owner: object, label: str, paths: Sequence[str], relied_on_by: str = _RELIED_ON_BY) -> None:
    """Raise KittyInternalsMissing, for `relied_on_by`, naming the first dotted attribute path `owner` lacks."""
    for path in paths:
        value = owner
        for name in path.split("."):
            if not hasattr(value, name):
                raise KittyInternalsMissing(f"{label}.{path}", relied_on_by)
            value = getattr(value, name)


def require_fields(name: str, found: Sequence[str], needed: Sequence[str], relied_on_by: str = _RELIED_ON_BY) -> None:
    """Raise KittyInternalsMissing, for `relied_on_by`, naming `name` with the `needed` fields (or parameters) unless
    `found` is them."""
    if tuple(found) != tuple(needed):
        raise KittyInternalsMissing(f"{name}({', '.join(needed)})", relied_on_by)


def _fields(named_tuple: object) -> tuple[str, ...]:
    """A NamedTuple class's field names; none for anything else."""
    return cast("tuple[str, ...]", getattr(named_tuple, "_fields", ()))


def parameters(function: object) -> tuple[str, ...]:
    """The parameter names of `function` as called (a bound method's without `self`); none when it has no signature."""
    try:
        return tuple(inspect.signature(cast("Callable[..., object]", function)).parameters)
    except (TypeError, ValueError):
        return ()


def kitty_module(name: str, relied_on_by: str = _RELIED_ON_BY) -> ModuleType:
    """kitty's module `name`; raises KittyInternalsMissing naming it, for `relied_on_by`, when it is missing."""
    try:
        return importlib.import_module(name)
    except ImportError as error:
        raise KittyInternalsMissing(name, relied_on_by) from error


def kitty_attribute(owner: ModuleType | type, name: str, relied_on_by: str = _RELIED_ON_BY) -> object:
    """`owner`'s attribute `name`; raises KittyInternalsMissing naming it, for `relied_on_by`, when it is missing."""
    if not hasattr(owner, name):
        where = owner.__name__ if isinstance(owner, ModuleType) else f"{owner.__module__}.{owner.__qualname__}"
        raise KittyInternalsMissing(f"{where}.{name}", relied_on_by)
    return getattr(owner, name)

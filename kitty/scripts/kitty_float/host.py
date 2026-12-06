"""The float host: an overlay window that kitty lays out as a box at the bottom-right of the tab area. In-process only.

kitty 0.51.1 has no floating windows. This module launches an ordinary overlay
over the active pane, then takes over its geometry and rendering through
kitty internals; it is the only module that touches them:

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
  base64-decoded value as `data["value"]`).
- `tab.borders` (tabs.py:284, borders.py) is wrapped: kitty draws rounded window
  outlines after the windows (child-monitor.c:1160), so an outline under the box
  would cross it. While the box shows, outlines it overlaps are sent to
  `set_borders_rects` square, drawn before the windows.
- The tab is marked as floating the overlay (FLOAT_MARK): one float per tab.
  Opening another in that tab closes the open one instead, so the patches on
  the tab always come off in the order they went on.
- Everything is undone in the overlay's `actions_on_close`, which kitty runs
  before it removes the window and lays the tab out again (boss.py:1190). The
  float closes its overlay when kitty moves it to another tab (detach_window),
  or when one of its callbacks fails; a failure is shown in kitty's error window.

When kitty lacks an internal this needs, or its shape changed, opening raises KittyInternalsMissing naming it.
"""

from __future__ import annotations

import importlib
import inspect
import traceback
from collections.abc import Callable, Mapping, MutableSequence, Sequence
from dataclasses import dataclass
from types import ModuleType
from typing import Final, Protocol, cast

from kitty_float.geometry import BorderRect, Bounds, Box, CellSize, Rect, largest_box, place_box, square_outlines_under
from kitty_float.protocol import AREA_ENV, BOX_VAR, BoxSize, parse, value

MARGIN_CELLS: Final = 1
"""Cells kept free between the box and the right and bottom edges of the tab area."""
FLOAT_MARK: Final = "kitty_float"
"""The tab attribute holding the overlay the tab floats, while it does."""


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
    later: Callable[[Callable[[], None]], None]
    """Run the callback on a later tick of kitty's main loop, outside any layout."""


class KittyInternalsMissing(RuntimeError):
    """kitty lacks an internal the float relies on, or its shape changed (a kitty upgrade moved it)."""

    def __init__(self, name: str) -> None:
        super().__init__(f"kitty has no `{name}`, which kitty_float relies on (scripts/kitty_float/host.py)")


_BOSS_INTERNALS: Final = ("window_id_map", "show_error", "mark_window_for_close")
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
    launch_module = _module("kitty.launch")
    launch = cast("Callable[..., object]", _attribute(launch_module, "launch"))
    parse_launch_args = cast("Callable[[list[str]], _LaunchSpec]", _attribute(launch_module, "parse_launch_args"))
    geometry = cast("Callable[..., object]", _attribute(_module("kitty.types"), "WindowGeometry"))
    _require_fields("kitty.types.WindowGeometry", _fields(geometry)[: len(_GEOMETRY_FIELDS)], _GEOMETRY_FIELDS)
    fast_data_types = _module("kitty.fast_data_types")
    cell_size_for_window = cast("Callable[[int], tuple[int, int]]", _attribute(fast_data_types, "cell_size_for_window"))
    update_window_visibility = cast(
        "Callable[[int, int, int, bool], None]", _attribute(fast_data_types, "update_window_visibility")
    )
    add_timer = cast(
        "Callable[[Callable[[int | None], None], float, bool], int]", _attribute(fast_data_types, "add_timer")
    )
    borders_module = _module("kitty.borders")
    _attribute(borders_module, "set_borders_rects")
    border = _attribute(borders_module, "Border")
    _require_fields("kitty.borders.Border", tuple(f for f in _BORDER_FIELDS if f in _fields(border)), _BORDER_FIELDS)
    layout = cast("type", _attribute(_module("kitty.layout.base"), "Layout"))
    tab_content_area = _attribute(layout, "tab_content_area")
    _require_fields("kitty.layout.base.Layout.tab_content_area", _parameters(tab_content_area), ("self", "all_windows"))

    def launch_window(boss: FloatBoss, args: Sequence[str], tab: KittyTab) -> KittyWindow | None:
        spec = parse_launch_args(list(args))
        return cast("KittyWindow | None", launch(boss, spec.opts, spec.args, target_tab=tab))

    def window_geometry(rect: Rect, size: BoxSize) -> WindowGeometry:
        return cast("WindowGeometry", geometry(*rect, size.columns, size.lines))

    def cell_size(os_window_id: int) -> CellSize:
        return CellSize(*cell_size_for_window(os_window_id))

    def render(window: KittyWindow, visible: bool) -> None:
        update_window_visibility(window.os_window_id, window.tab_id, window.id, visible)

    def later(callback: Callable[[], None]) -> None:
        add_timer(lambda _timer_id: callback(), 0, False)

    return KittyInternals(
        launch_window, window_geometry, cell_size, cast("BordersModule", borders_module), render, later
    )


def open_in_kitty(boss: FloatBoss, window_id: int, argv: Sequence[str], error_title: str) -> KittyWindow | None:
    """open_float with the running kitty's internals."""
    return open_float(boss, window_id, argv, load_internals(), error_title)


def open_float(
    boss: FloatBoss, window_id: int, argv: Sequence[str], internals: KittyInternals, error_title: str
) -> KittyWindow | None:
    """Open `argv` in an overlay over window `window_id`, floating as a box once its program asks for a size; the overlay.

    The overlay starts at the pane's size, hidden, with the largest box it can get in its environment (AREA_ENV).
    When the tab already floats an overlay, that one closes instead and this returns None: one float per tab.
    A later failure of the float closes it and shows in kitty's error window under `error_title`.
    Raises KittyInternalsMissing, before launching anything, when kitty's objects lack what the float patches.
    """
    _require(boss, "boss", _BOSS_INTERNALS)
    pane = boss.window_id_map[window_id]
    _require(pane, "window", _WINDOW_INTERNALS)
    tab = pane.tabref()
    assert tab is not None, f"window {window_id} is in no tab"
    _require(tab, "tab", _TAB_INTERNALS)
    floating = cast("KittyWindow | None", vars(tab).get(FLOAT_MARK))
    if floating is not None:
        boss.mark_window_for_close(floating)
        return None
    largest = largest_box(tab_area(tab), internals.cell_size(tab.os_window_id), MARGIN_CELLS)
    overlay = internals.launch(boss, _launch_args(window_id, largest, argv), tab)
    if overlay is None:
        raise RuntimeError(f"kitty launched no overlay over window {window_id}")
    Float(_Kitty(boss, internals, error_title), overlay, pane, tab).install()
    return overlay


def tab_area(tab: KittyTab) -> Rect:
    """The tab's area for windows, in pixels: the OS window less the tab bar and the docks."""
    area = tab.current_layout.tab_content_area(tab.windows)
    return Rect(area.left, area.top, area.left + area.width, area.top + area.height)


@dataclass(frozen=True, slots=True)
class _Kitty:
    """What a float calls on kitty beyond the windows and the tab it patches."""

    boss: FloatBoss
    internals: KittyInternals
    error_title: str


class Float:
    """One overlay floating over its tab: the patches that make kitty lay it out as the box, and their undoing."""

    def __init__(self, kitty: _Kitty, overlay: KittyWindow, pane: KittyWindow, tab: KittyTab) -> None:
        self._kitty = kitty
        self._overlay = overlay
        self._pane = pane
        self._tab = tab
        self._requested: BoxSize | None = None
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
        self._patches.set(self._tab, FLOAT_MARK, self._overlay)
        self._patches.set(self._overlay, "set_geometry", self._lay_out)
        self._patches.set(self._overlay, "set_visible_in_layout", self._set_visible)
        self._patches.set(self._pane, "set_visible_in_layout", _ignore_layout_visibility)
        self._patches.set(self._tab, "borders", self._draw_borders)
        self._overlay.watchers.on_set_user_var.append(self._on_user_var)
        self._overlay.actions_on_close.append(self._on_close)
        self._tab.relayout()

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
        text = data.get("value")
        size = parse(text) if data.get("key") == BOX_VAR and text is not None else None
        if size is not None and size != self._requested and not self._closing:
            self._requested = size
            self._tab.relayout()

    def _place(self, slot: WindowGeometry) -> None:
        """Its slot until the first request, then the box placed in the current tab area."""
        self._close_if_moved()
        if self._requested is None or self._closing:
            self._box = None
            self._set_overlay_geometry(slot)
            return
        self._box = box = place_box(
            tab_area(self._tab), self._kitty.internals.cell_size(self._tab.os_window_id), self._requested, MARGIN_CELLS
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


def _launch_args(window_id: int, largest: BoxSize, argv: Sequence[str]) -> list[str]:
    return ["--type=overlay", "--cwd=current", f"--next-to=id:{window_id}", f"--env={AREA_ENV}={value(largest)}", *argv]


def _require(owner: object, label: str, paths: Sequence[str]) -> None:
    """Raise KittyInternalsMissing naming the first dotted attribute path `owner` lacks."""
    for path in paths:
        value = owner
        for name in path.split("."):
            if not hasattr(value, name):
                raise KittyInternalsMissing(f"{label}.{path}")
            value = getattr(value, name)


def _require_fields(name: str, found: Sequence[str], needed: Sequence[str]) -> None:
    """Raise KittyInternalsMissing naming `name` with the `needed` fields (or parameters) unless `found` is them."""
    if tuple(found) != tuple(needed):
        raise KittyInternalsMissing(f"{name}({', '.join(needed)})")


def _fields(named_tuple: object) -> tuple[str, ...]:
    """A NamedTuple class's field names; none for anything else."""
    return cast("tuple[str, ...]", getattr(named_tuple, "_fields", ()))


def _parameters(function: object) -> tuple[str, ...]:
    try:
        return tuple(inspect.signature(cast("Callable[..., object]", function)).parameters)
    except (TypeError, ValueError):
        return ()


def _module(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ImportError as error:
        raise KittyInternalsMissing(name) from error


def _attribute(owner: ModuleType | type, name: str) -> object:
    if not hasattr(owner, name):
        where = owner.__name__ if isinstance(owner, ModuleType) else f"{owner.__module__}.{owner.__qualname__}"
        raise KittyInternalsMissing(f"{where}.{name}")
    return getattr(owner, name)

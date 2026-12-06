"""No-UI kitten for the live float tests: writes what kitty's own objects say about a float, as JSON (`Probe`).

  kitten float_probe.py OUT OVERLAY_ID PANE_ID      (OVERLAY_ID 0: no overlay yet)

kitty's remote control has no pixel geometry, layout visibility or border
rects, so the test reads them in-process, through the float host's view of
kitty (kitty_float.host): the overlay's layout flag, screen size and the box it
shows (None while hidden), the pane's layout flag, the host's patches still
installed, the border rects kitty sends for the tab right now, and the tab area
and cell size the box is placed in.
"""

from __future__ import annotations

import importlib
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

if TYPE_CHECKING:
    from kitty_float.geometry import BorderRect, Box
    from kitty_float.host import BordersModule, FloatBoss, KittyTab, KittyWindow

    class Screen(Protocol):
        @property
        def columns(self) -> int: ...
        @property
        def lines(self) -> int: ...

    class ProbedWindow(KittyWindow, Protocol):
        @property
        def is_visible_in_layout(self) -> bool: ...
        @property
        def screen(self) -> Screen: ...

    class ProbedTab(KittyTab, Protocol):
        def relayout_borders(self) -> None: ...

    class ProbedBoss(FloatBoss, Protocol):
        @property
        def window_id_map(self) -> Mapping[int, ProbedWindow]: ...

    class KittyBorder(BorderRect, Protocol):
        @property
        def color(self) -> object: ...


class OverlayState(TypedDict):
    visible: bool
    """kitty's layout flag, which follows the pane's slot."""
    screen: list[int]
    """[columns, lines]."""
    box: list[int] | None
    """The pixel rect the overlay shows as; None while it is hidden."""


class Probe(TypedDict):
    overlay: OverlayState | None
    """None once the overlay is closed (or before it opens)."""
    pane_visible: bool
    patched: list[str]
    """The float host's patches still on the pane and the tab."""
    borders_restored: bool
    """Whether the tab's border painter and kitty.borders' sender are kitty's own again."""
    borders: list[list[int | str]]
    """The border rects kitty sends for the tab: [left, top, right, bottom, render, radius, color]."""
    area: list[int]
    cell: list[int]


def main(args: list[str]) -> None:
    """Required by kitty's kitten loader; never called for a no-UI kitten."""


def handle_result(args: list[str], answer: None, target_window_id: int, boss: ProbedBoss) -> None:
    out, overlay_id, pane_id = Path(args[1]), int(args[2]), int(args[3])
    scripts = str(Path(main.__code__.co_filename).resolve().parents[2])
    sys.path.insert(0, scripts)
    try:
        from kitty_float import host
    finally:
        sys.path.remove(scripts)
    pane = boss.window_id_map[pane_id]
    tab = cast("ProbedTab | None", pane.tabref())
    assert tab is not None
    overlay = boss.window_id_map.get(overlay_id)
    area = host.tab_area(tab)
    cell = host.load_internals().cell_size(tab.os_window_id)
    state: Probe = {
        "overlay": None if overlay is None else _overlay_state(overlay),
        "pane_visible": pane.is_visible_in_layout,
        "patched": [
            f"{owner}.{name}"
            for owner, obj, name in (("pane", pane, "set_visible_in_layout"), ("tab", tab, host.FLOAT_MARK))
            if name in vars(obj)
        ],
        "borders_restored": _borders_restored(tab),
        "borders": [_border(rect) for rect in _sent_borders(tab)],
        "area": list(area),
        "cell": [cell.width, cell.height],
    }
    out.write_text(json.dumps(state))


handle_result.__dict__["no_ui"] = True


def _overlay_state(overlay: ProbedWindow) -> OverlayState:
    host_float = getattr(vars(overlay).get("set_geometry"), "__self__", None)
    box = cast("Box | None", getattr(host_float, "box", None))
    return {
        "visible": overlay.is_visible_in_layout,
        "screen": [overlay.screen.columns, overlay.screen.lines],
        "box": None if box is None else list(box.rect),
    }


def _borders_restored(tab: ProbedTab) -> bool:
    borders = importlib.import_module("kitty.borders")
    fast_data_types = importlib.import_module("kitty.fast_data_types")
    return type(tab.borders) is borders.Borders and borders.set_borders_rects is fast_data_types.set_borders_rects


def _sent_borders(tab: ProbedTab) -> list[KittyBorder]:
    """The border rects kitty sends as it draws the tab's borders again, the float's squaring included."""
    borders = cast("BordersModule", importlib.import_module("kitty.borders"))
    send = borders.set_borders_rects
    sent: list[KittyBorder] = []

    def spy(os_window_id: int, tab_id: int, rects: Sequence[BorderRect]) -> None:
        sent[:] = cast("Sequence[KittyBorder]", rects)
        send(os_window_id, tab_id, rects)

    borders.set_borders_rects = spy
    try:
        tab.relayout_borders()
    finally:
        borders.set_borders_rects = send
    return sent


def _border(rect: KittyBorder) -> list[int | str]:
    return [rect.left, rect.top, rect.right, rect.bottom, int(rect.render), rect.radius, str(rect.color)]

"""Where the floating box goes: bottom-right or top-centre in the tab area, inside a margin, clamped to the area.

Pure: pixels and cells in, pixels and cells out. The host feeds it kitty's current tab area on every layout, and
the border rects kitty computes for the tab.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple, Protocol, Self, TypeVar

from kitty_float.protocol import BoxSize


class Bounds(Protocol):
    """Anything with pixel edges, right and bottom exclusive (a Rect, kitty's border rects and window geometries)."""

    @property
    def left(self) -> int: ...
    @property
    def top(self) -> int: ...
    @property
    def right(self) -> int: ...
    @property
    def bottom(self) -> int: ...


class BorderRect(Bounds, Protocol):
    """Mirrors kitty.borders.Border: one rect kitty draws around or between windows."""

    @property
    def render(self) -> bool: ...
    @property
    def radius(self) -> int: ...
    def _replace(self, *, render: bool = ..., radius: int = ...) -> Self: ...


_Rect = TypeVar("_Rect", bound=BorderRect)


class Rect(NamedTuple):
    """A pixel rectangle in the OS window, right and bottom exclusive."""

    left: int
    top: int
    right: int
    bottom: int


@dataclass(frozen=True, slots=True)
class CellSize:
    """One cell in pixels."""

    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Box:
    """The placed box: its pixel rect and its size in cells."""

    rect: Rect
    size: BoxSize


class Anchor(Enum):
    """Where in the tab area the box sits."""

    BOTTOM_RIGHT = "bottom-right"
    """In the bottom-right corner, inside the margin (which-key)."""
    TOP_CENTRE = "top-centre"
    """Centred left to right, the margin below the top (the Pickers)."""


def largest_box(area: Rect, cell: CellSize, margin: int) -> BoxSize:
    """The biggest box that fits in `area` inside a `margin`-cell margin on every side; at least 1x1."""
    return BoxSize(
        _fit(_cells(area.right - area.left, cell.width), margin),
        _fit(_cells(area.bottom - area.top, cell.height), margin),
    )


def place_box(area: Rect, cell: CellSize, requested: BoxSize, margin: int, anchor: Anchor = Anchor.BOTTOM_RIGHT) -> Box:
    """`requested`, shrunk to fit, at `anchor` in `area` inside a `margin`-cell margin.

    In an area too small for the margin, the margin gives way first, then the box (never below 1x1).
    """
    largest = largest_box(area, cell, margin)
    size = requested.clamped(largest)
    width, height = size.columns * cell.width, size.lines * cell.height
    if anchor is Anchor.TOP_CENTRE:
        spare_columns = max(0, _cells(area.right - area.left, cell.width) - size.columns)
        left = area.left + spare_columns // 2 * cell.width
        top = area.top + _margin_cells(area.bottom - area.top, cell.height, size.lines, margin) * cell.height
        return Box(Rect(left, top, left + width, top + height), size)
    right = area.right - _margin_cells(area.right - area.left, cell.width, size.columns, margin) * cell.width
    bottom = area.bottom - _margin_cells(area.bottom - area.top, cell.height, size.lines, margin) * cell.height
    return Box(Rect(right - width, bottom - height, right, bottom), size)


def overlaps(a: Bounds, b: Bounds) -> bool:
    """Whether the two rects share at least one pixel."""
    return a.left < b.right and b.left < a.right and a.top < b.bottom and b.top < a.bottom


def square_outlines_under(rects: Sequence[_Rect], box: Rect) -> list[_Rect]:
    """`rects` with every rounded outline the box overlaps made square, so it is drawn before the windows, under the box.

    kitty sends a rounded outline as its four edges (not rendered) plus one rect with a radius (drawn after the windows).
    """
    outlines = [rect for rect in rects if rect.radius and overlaps(rect, box)]

    def squared(rect: _Rect) -> _Rect:
        # `_replace` is a NamedTuple's public copy-with-changes, protected only by name.
        if rect.radius:
            return rect._replace(radius=0) if overlaps(rect, box) else rect  # pyright: ignore[reportPrivateUsage]
        if not rect.render and any(_within(rect, outline) for outline in outlines):
            return rect._replace(render=True)  # pyright: ignore[reportPrivateUsage]
        return rect

    return [squared(rect) for rect in rects]


def _within(inner: Bounds, outer: Bounds) -> bool:
    return (
        outer.left <= inner.left
        and outer.top <= inner.top
        and inner.right <= outer.right
        and inner.bottom <= outer.bottom
    )


def _cells(pixels: int, cell: int) -> int:
    return max(0, pixels) // cell


def _fit(cells: int, margin: int) -> int:
    return max(1, cells - 2 * margin)


def _margin_cells(pixels: int, cell: int, box_cells: int, margin: int) -> int:
    """The margin, in cells, kept at the right/bottom: `margin`, or the room left beside the box if that is less."""
    return max(0, min(margin, _cells(pixels, cell) - box_cells))

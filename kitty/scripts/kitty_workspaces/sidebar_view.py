"""Sidebar rendering: Workspace rows laid out as fixed-width text lines. Pure, no I/O.

The first line is the header `Workspaces`, then an error line while kitty
cannot be reached; one line per Workspace follows, or a placeholder when
none is open. A row line reads `<marker><n> <name> <tabs>`:
the marker is `▸` on the active Workspace and a space elsewhere, `n` is the
Workspace index right-aligned to the widest index, and the tab count sits at
the right edge. Number and tab count always stay visible; the name takes the
cells left between them and is cut with `…` when it does not fit. When no
cell is left for the name it is dropped, and a width too narrow even for
marker, number and tab count cuts the line itself with `…`. Every line is
exactly `width` cells wide, so nothing wraps.

Lines carry a style instead of escape codes; the terminal adapter styles them.
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass

from kitty_workspaces.cells import cell_width, fit
from kitty_workspaces.domain import WorkspaceRow, active_row

HEADER = "Workspaces"
PLACEHOLDER = "No open Workspaces"
ACTIVE_MARKER = "▸"


class LineStyle(enum.Enum):
    HEADER = enum.auto()
    ROW = enum.auto()
    ACTIVE_ROW = enum.auto()
    SELECTED_ROW = enum.auto()
    ACTIVE_SELECTED_ROW = enum.auto()
    EMPTY = enum.auto()
    ERROR = enum.auto()


_ROW_STYLES = {  # (is_active, is_selected)
    (False, False): LineStyle.ROW,
    (True, False): LineStyle.ACTIVE_ROW,
    (False, True): LineStyle.SELECTED_ROW,
    (True, True): LineStyle.ACTIVE_SELECTED_ROW,
}


@dataclass(frozen=True, slots=True)
class Line:
    text: str
    """Exactly the view's width in terminal cells."""
    style: LineStyle


@dataclass(frozen=True, slots=True)
class SidebarView:
    lines: tuple[Line, ...]
    line_rows: tuple[WorkspaceRow | None, ...]
    """The Workspace shown on each line; None on the header and placeholder."""

    def row_at(self, y: int) -> WorkspaceRow | None:
        """The Workspace on screen line `y` (0-based), e.g. under a click."""
        return self.line_rows[y] if 0 <= y < len(self.line_rows) else None


def render(
    rows: Sequence[WorkspaceRow], width: int, height: int, selected: int | None, error: str | None = None
) -> SidebarView:
    """Lay out `rows` in `height` lines of `width` cells.

    `selected` is the index of the Workspace under the keyboard selection.
    When the rows do not fit, they scroll so the selected Workspace, or the
    active one when nothing is selected, stays on screen. `error`, if any,
    takes the line under the header, cut to the width.
    """
    if height < 1:
        return SidebarView(lines=(), line_rows=())
    top = (Line(fit(HEADER, width), LineStyle.HEADER),)
    if error is not None:
        top += (Line(fit(error, width), LineStyle.ERROR),)
    if not rows:
        lines = (*top, Line(fit(PLACEHOLDER, width), LineStyle.EMPTY))[:height]
        return SidebarView(lines=lines, line_rows=(None,) * len(lines))
    visible = _scrolled(rows, max(height - len(top), 0), selected)
    index_width = len(str(rows[-1].index))
    lines = (*top, *(_row_line(row, width, index_width, row.index == selected) for row in visible))[:height]
    return SidebarView(lines=lines, line_rows=((None,) * len(top) + tuple(visible))[:height])


def _scrolled(rows: Sequence[WorkspaceRow], slots: int, selected: int | None) -> Sequence[WorkspaceRow]:
    anchor_row = next((row for row in rows if row.index == selected), None) or active_row(rows)
    anchor = 0 if anchor_row is None else rows.index(anchor_row)
    first = max(0, anchor - slots + 1)
    return rows[first : first + slots]


def _row_line(row: WorkspaceRow, width: int, index_width: int, is_selected: bool) -> Line:
    marker = ACTIVE_MARKER if row.is_active else " "
    prefix = f"{marker}{row.index:>{index_width}} "
    suffix = f" {row.tab_count}"
    name_width = width - cell_width(prefix) - cell_width(suffix)
    if name_width > 0:
        text = prefix + fit(row.name, name_width) + suffix
    else:
        text = fit(prefix + str(row.tab_count), width)
    return Line(text, _ROW_STYLES[row.is_active, is_selected])

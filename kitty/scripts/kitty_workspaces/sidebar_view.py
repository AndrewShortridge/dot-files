"""Sidebar rendering: Workspace rows laid out as fixed-width text lines. Pure, no I/O.

The first line is the header `Workspaces`, then an error line while kitty
cannot be reached; one row per Workspace follows, or a placeholder when
none is open. A row's first line reads `<marker><n><ad-hoc> <name> <tabs>`,
e.g. `▸2+scratch-api 3`: the marker is `▸` on the active Workspace and a
space elsewhere, `n` is the Workspace index right-aligned to the widest
index, `+` right after it marks an Ad-hoc Workspace (a space elsewhere, so
names stay aligned), and the tab count sits at the right edge. A Workspace
with an agent mark has the mark's glyph (AGENT_GLYPHS, kitty's own) and a
space left of the tab count, `<name> <glyph> <tabs>`; when more than one
Agent is in the mark's state, a space and their number follow the glyph,
`<name> <glyph> 2 <tabs>`, as kitty's tab symbol counts windows
(`program_status.combined_status_symbol`), the space keeping the glyph
two cells wide as kitty draws a private-use glyph followed by one. Marker,
number, mark with its count, and tab count are never cut; the name takes
the cells left between them and is cut with `…` when it does not fit. When
no cell is left for the name it is dropped, the mark and tab count then
following the number directly (`▸2+<glyph> 3`), and only a width too narrow
for marker, number, mark and tab count cuts the line itself with `…`, mark
included.

A Workspace with a Repo status takes a second line, which starts under the
name: the branch glyph (nf-dev-git_branch), or the worktree glyph
(nf-oct-repo_forked) in a linked worktree, or the commit glyph
(nf-oct-git_commit), which wins, when no branch is checked out; a space, and
the branch label, the one part cut with `…` to fit. A width too narrow for
the glyph and one cell of label cuts the whole line instead. While a rebase,
merge, cherry-pick, revert or bisect is in progress the line ends in its
word (OPERATION_WORDS) at the right edge, after a space; while the
repository has uncommitted changes it ends in the dirty mark `●`
(DIRTY_MARK), after the word when there is one, and when git could not
tell (a check that timed out, failed or could not start) in the unknown
mark `?` (UNKNOWN_MARK) in its place. Clean and not yet checked show
nothing there. Neither word nor mark is ever cut: the label gives way
first, down to no cell at all, and only a width too narrow for the glyph,
the word and the mark cuts the line, word and mark included; an agent mark
on the first line leaves this line as it is without one. A Workspace
without a Repo status takes one line. Both lines of a row map to its
Workspace, so a click on either selects it; numbering, Workspace order and
keyboard selection (by Workspace, sidebar) are the same either way. Every
line is exactly `width` cells wide, so nothing wraps; the glyphs are
private-use characters, one cell wide.

When the rows do not fit they scroll by line, keeping the selected
Workspace, or the active one, whole on screen; a two-line row at the bottom
edge may show only its first line.

Lines carry a style instead of escape codes; the terminal adapter styles
them, and draws a line's marks (Mark) in styles of their own on top of the
line's: the `+` muted, the agent mark (glyph and count) in its Agent
state's colour, one style per state, the operation word in the error
colour, the dirty mark in the warning colour, the unknown mark muted. The
agent mark of one Agent also takes the space after its glyph, the second
cell kitty draws the glyph across, so the glyph's two cells share one look.
A mark is set only on a part whole on screen.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from kitty_workspaces_agents import AgentState
from text_cells import cell_width, fit

from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import WorkspaceRow, active_row
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus

HEADER = "Workspaces"
PLACEHOLDER = "No open Workspaces"
ACTIVE_MARKER = "▸"
AD_HOC_MARKER = "+"
GIT_BRANCH = "\ue725"
"""nf-dev-git_branch: the lead glyph of a Repo status line with a branch checked out."""
GIT_COMMIT = "\uf417"
"""nf-oct-git_commit: the lead glyph of a Repo status line with no branch checked out."""
REPO_FORKED = "\uf402"
"""nf-oct-repo_forked: the lead glyph of a linked worktree's Repo status line with a branch checked out."""
OPERATION_WORDS: Final[Mapping[Operation, str]] = {
    Operation.REBASE: "REBASE",
    Operation.MERGE: "MERGE",
    Operation.CHERRY_PICK: "PICK",
    Operation.REVERT: "REVERT",
    Operation.BISECT: "BISECT",
}
"""The word at the right edge of a Repo status line for each operation in progress; NONE has none."""
DIRTY_MARK = "●"
"""At the right edge of a Repo status line while the repository has uncommitted changes."""
UNKNOWN_MARK = "?"
"""Where DIRTY_MARK goes when git could not tell whether the repository has uncommitted changes."""
AGENT_GLYPHS: Final[Mapping[AgentState, str]] = {
    AgentState.BLOCKED: "\uf071",
    AgentState.ERROR: "\ue654",
    AgentState.DONE: "\uf00c",
    AgentState.WORKING: "\uf110",
}
"""The glyph of a Workspace row's agent mark for each Agent state, kitty 0.51.1's (`program_status.status_symbol`)."""


class LineStyle(enum.Enum):
    HEADER = enum.auto()
    ROW = enum.auto()
    ACTIVE_ROW = enum.auto()
    SELECTED_ROW = enum.auto()
    ACTIVE_SELECTED_ROW = enum.auto()
    EMPTY = enum.auto()
    ERROR = enum.auto()
    REPO_STATUS = enum.auto()
    """A row's second line, its Repo status: muted."""


_ROW_STYLES = {  # (is_active, is_selected)
    (False, False): LineStyle.ROW,
    (True, False): LineStyle.ACTIVE_ROW,
    (False, True): LineStyle.SELECTED_ROW,
    (True, True): LineStyle.ACTIVE_SELECTED_ROW,
}


class MarkStyle(enum.Enum):
    """A style a part of a line is drawn in on top of the line's own."""

    AD_HOC = enum.auto()
    """The Ad-hoc marker `+`: muted."""
    OPERATION = enum.auto()
    """The operation word on a Repo status line: the error colour."""
    DIRTY = enum.auto()
    """The dirty mark on a Repo status line: the warning colour."""
    UNKNOWN = enum.auto()
    """The unknown mark on a Repo status line, in the dirty mark's place: muted."""
    AGENT_BLOCKED = enum.auto()
    """A Workspace row's agent mark, glyph and count, while its Agent state is blocked: red."""
    AGENT_ERROR = enum.auto()
    """A Workspace row's agent mark, glyph and count, while its Agent state is error: the red of blocked."""
    AGENT_WORKING = enum.auto()
    """A Workspace row's agent mark, glyph and count, while its Agent state is working: yellow."""
    AGENT_DONE = enum.auto()
    """A Workspace row's agent mark, glyph and count, while its Agent state is done: blue."""


_AGENT_MARK_STYLES: Final[Mapping[AgentState, MarkStyle]] = {
    AgentState.BLOCKED: MarkStyle.AGENT_BLOCKED,
    AgentState.ERROR: MarkStyle.AGENT_ERROR,
    AgentState.DONE: MarkStyle.AGENT_DONE,
    AgentState.WORKING: MarkStyle.AGENT_WORKING,
}
"""The style of a Workspace row's agent mark for each Agent state; colour is never its only signal, each has its glyph."""


_DIRTY_MARKS: Final[Mapping[Dirty, tuple[str, MarkStyle]]] = {
    Dirty.DIRTY: (DIRTY_MARK, MarkStyle.DIRTY),
    Dirty.UNKNOWN: (UNKNOWN_MARK, MarkStyle.UNKNOWN),
}
"""The mark at the right edge of a Repo status line for each dirty state, and its style; the others show none."""


@dataclass(frozen=True, slots=True)
class Mark:
    """The part `text[start:end]` of a line, drawn in `style`."""

    start: int
    end: int
    style: MarkStyle


@dataclass(frozen=True, slots=True)
class Line:
    text: str
    """Exactly the view's width in terminal cells."""
    style: LineStyle
    marks: tuple[Mark, ...] = ()
    """The parts of `text` drawn in a style of their own, in order and apart."""


@dataclass(frozen=True, slots=True)
class SidebarView:
    lines: tuple[Line, ...]
    line_rows: tuple[WorkspaceRow | None, ...]
    """The Workspace shown on each line, on both lines of a two-line row; None on the header and placeholder."""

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
    slots = max(height - len(top), 0)
    index_width = len(str(rows[-1].index))
    lines = list(top)
    line_rows: list[WorkspaceRow | None] = [None] * len(top)
    for row in _scrolled(rows, slots, selected):
        if len(lines) >= height:
            break
        for line in _row_lines(row, width, index_width, row.index == selected):
            lines.append(line)
            line_rows.append(row)
    return SidebarView(lines=tuple(lines[:height]), line_rows=tuple(line_rows[:height]))


def _scrolled(rows: Sequence[WorkspaceRow], slots: int, selected: int | None) -> Sequence[WorkspaceRow]:
    """The rows from the first one shown: as far up as `slots` lines keep the anchor row whole on screen."""
    anchor_row = next((row for row in rows if row.index == selected), None) or active_row(rows)
    first = 0 if anchor_row is None else rows.index(anchor_row)
    used = _height(rows[first])
    while first > 0 and used + _height(rows[first - 1]) <= slots:
        first -= 1
        used += _height(rows[first])
    return rows[first:]


def _height(row: WorkspaceRow) -> int:
    return 1 if row.repo is None else 2


def _row_lines(row: WorkspaceRow, width: int, index_width: int, is_selected: bool) -> tuple[Line, ...]:
    marker = ACTIVE_MARKER if row.is_active else " "
    prefix = f"{marker}{row.index:>{index_width}}{AD_HOC_MARKER if row.is_ad_hoc else ' '}"
    mark = None if row.agent is None else _agent_mark(row.agent)
    tail = str(row.tab_count) if mark is None else f"{mark} {row.tab_count}"
    name_width = width - cell_width(prefix) - 1 - cell_width(tail)
    tail_at: int | None
    if name_width > 0:
        text = f"{prefix}{fit(row.name, name_width)} {tail}"
        tail_at = len(text) - len(tail)
    else:
        text = fit(prefix + tail, width)
        # A cut line is narrower than `prefix + tail`, so it never starts with the whole of it.
        tail_at = len(prefix) if text.startswith(prefix + tail) else None
    mark_span = None if mark is None or tail_at is None else (tail_at, tail_at + len(mark))
    first = Line(text, _ROW_STYLES[row.is_active, is_selected], _first_line_marks(row, text, len(prefix), mark_span))
    if row.repo is None:
        return (first,)
    return first, _status_line(row.repo, cell_width(prefix), width)


def _first_line_marks(
    row: WorkspaceRow, text: str, prefix_length: int, mark_span: tuple[int, int] | None
) -> tuple[Mark, ...]:
    """The `+` ending the prefix and the agent mark on `row`'s first line `text`, each only while whole.

    The prefix is the first `prefix_length` characters; `mark_span` is where the agent mark's glyph and count start
    and end in `text`, None when the row has no agent mark or the line itself is cut. The agent mark's Mark is its
    glyph and count; for one Agent, the glyph and the space after it, which kitty draws the glyph across.
    """
    marks: list[Mark] = []
    at = prefix_length - 1
    if row.is_ad_hoc and text[at : at + 1] == AD_HOC_MARKER:
        marks.append(Mark(at, at + 1, MarkStyle.AD_HOC))
    if row.agent is not None and mark_span is not None:
        # kitty draws a lone glyph across the space after it and gives that cell the glyph's colour (fonts.c
        # render_line), so a lone glyph's Mark takes that space, lest it stay in the line's look as a block of the
        # colour on a selected row; a count's glyph already has its space inside the Mark, which ends before the
        # space ahead of the tab count.
        start, end = mark_span
        lone = row.agent.count == 1
        marks.append(Mark(start, end + (1 if lone else 0), _AGENT_MARK_STYLES[row.agent.state]))
    return tuple(marks)


def _agent_mark(mark: AgentMark) -> str:
    """The text of a row's agent mark: its state's glyph, then a space and the count when more than one Agent is in it."""
    glyph = AGENT_GLYPHS[mark.state]
    return glyph if mark.count == 1 else f"{glyph} {mark.count}"


def _status_line(repo: RepoStatus, indent: int, width: int) -> Line:
    """The Repo status line of `repo`, its glyph `indent` cells in."""
    lead = " " * indent + _lead_glyph(repo) + " "
    parts = _edge_parts(repo)
    if not parts:
        label_width = width - cell_width(lead)
        text = lead + fit(repo.branch_label, label_width) if label_width > 0 else fit(lead + repo.branch_label, width)
        return Line(text, LineStyle.REPO_STATUS)
    edge = " ".join(part for part, _ in parts)
    label_width = width - cell_width(lead) - 1 - cell_width(edge)
    text = lead + fit(repo.branch_label, label_width) + " " + edge if label_width >= 0 else fit(lead + edge, width)
    if not text.endswith(edge):
        return Line(text, LineStyle.REPO_STATUS)
    return Line(text, LineStyle.REPO_STATUS, _edge_marks(parts, len(text)))


def _edge_parts(repo: RepoStatus) -> list[tuple[str, MarkStyle]]:
    """What ends `repo`'s line, in order, each with its style: the operation word, then the dirty mark."""
    parts: list[tuple[str, MarkStyle]] = []
    word = OPERATION_WORDS.get(repo.operation)
    if word is not None:
        parts.append((word, MarkStyle.OPERATION))
    dirty_mark = _DIRTY_MARKS.get(repo.dirty)
    if dirty_mark is not None:
        parts.append(dirty_mark)
    return parts


def _edge_marks(parts: list[tuple[str, MarkStyle]], end: int) -> tuple[Mark, ...]:
    """A Mark for each of `parts`, which end a line of `end` characters one space apart."""
    marks: list[Mark] = []
    for part, style in reversed(parts):
        marks.append(Mark(end - len(part), end, style))
        end -= len(part) + 1
    return tuple(reversed(marks))


def _lead_glyph(repo: RepoStatus) -> str:
    if repo.detached:
        return GIT_COMMIT
    return REPO_FORKED if repo.linked_worktree else GIT_BRANCH

# kittens/which_key_box.py
# The floating which-key box: how big it asks to be, how it is styled and how
# its frame is drawn.
#
# The popup is the content of a box the float host places at the bottom-right
# of the tab area (scripts/kitty_float). The kitten lays out the current
# level's sections, asks for `box_size(...)` with kitty_float.protocol.request,
# and once the host has resized its screen draws `render(...)` over all of it:
#
#   ╭─ which-key g ─────────────╮
#   │ s  →  save workspace re…  │
#   ╰───────────────────────────╯
#
# The title (with the keys descended so far) rides in the top edge, so the
# frame costs two lines and four columns ("│ " and " │"). A screen too small for
# a frame shows the content alone.
#
# PURE: no kitty imports, no terminal, no I/O; widths are display widths
# (scripts/text_cells) with SGR escapes ignored.

from collections.abc import Sequence

from kitty_float.protocol import BoxSize
from text_cells import cell_width, truncate, visible_width

# Styling, as (on, off) SGR pairs. Palette-indexed on purpose: kitty resolves
# the slot from the live theme, so switching themes (themes kitten / `kitty @
# set-colors`) restyles the box with no code or lookup here.
# Key cells: bold magenta (slot 5); off = bold off + default fg.
KEY_SGR = ("\x1b[1;35m", "\x1b[22;39m")
# Section headers: bold underline bright white (slot 15), a step brighter than
# the default-foreground descriptions; off = bold, underline off + default fg.
HEADER_SGR = ("\x1b[1;4;97m", "\x1b[22;24;39m")
# The frame: slot 4, which the user's theme also gives the active pane border,
# so the box reads as the focused surface.
FRAME_SGR = ("\x1b[34m", "\x1b[39m")
# The title (which-key + the keys so far): bold bright white like the headers.
TITLE_SGR = ("\x1b[1;97m", "\x1b[22;39m")

TITLE = "which-key"
FRAME_COLUMNS = 4  # "│ " + content + " │"
FRAME_LINES = 2  # top and bottom edges
# The top edge around the title: "╭─ " + title + " " + at least one "─" + "╮".
_TITLE_EDGE = 6


def title(breadcrumb: Sequence[str]) -> str:
    """The box title: `which-key`, then the keys descended so far (display names)."""
    return " ".join((TITLE, *breadcrumb))


def has_frame(size: BoxSize) -> bool:
    """Whether a box of `size` has room for the frame around at least one cell of content."""
    return size.columns > FRAME_COLUMNS and size.lines > FRAME_LINES


def content_width(size: BoxSize) -> int:
    """Columns the content gets inside a box of `size`."""
    return size.columns - FRAME_COLUMNS if has_frame(size) else size.columns


def content_lines(size: BoxSize) -> int:
    """Lines the content gets inside a box of `size`."""
    return size.lines - FRAME_LINES if has_frame(size) else size.lines


def box_size(block: Sequence[str], box_title: str, area: BoxSize) -> BoxSize:
    """The box `block` (laid-out content lines) needs under `box_title`, clamped to `area` (the largest box)."""
    widest = max((visible_width(line) for line in block), default=0)
    columns = max(widest + FRAME_COLUMNS, cell_width(box_title) + _TITLE_EDGE)
    lines = max(len(block), 1) + FRAME_LINES
    return BoxSize(columns, lines).clamped(area)


def render(block: Sequence[str], box_title: str, size: BoxSize) -> list[str]:
    """The box's screen: exactly `size.lines` lines, each `size.columns` wide, framed in FRAME_SGR.

    `block` must already fit `content_width(size)` (lay it out at that width);
    lines beyond `content_lines(size)` are cut, the last kept line becoming "…".
    """
    rows = _crop(block, content_lines(size))
    if not has_frame(size):
        return rows
    inner = content_width(size)
    on, off = FRAME_SGR
    side = on + "│" + off
    body = [side + " " + row + " " * (inner - visible_width(row)) + " " + side for row in rows]
    bottom = on + "╰" + "─" * (size.columns - 2) + "╯" + off
    return [_top_edge(box_title, size.columns), *body, bottom]


def _crop(block: Sequence[str], lines: int) -> list[str]:
    """`block` padded with blank lines or cut to `lines` lines (the last kept one "…")."""
    if len(block) <= lines:
        return [*block, *[""] * (lines - len(block))]
    return [*block[: lines - 1], "…"]


def _top_edge(box_title: str, columns: int) -> str:
    """The top edge: "╭─ <title> ───╮", the title cut to fit (left out when nothing fits)."""
    on, off = FRAME_SGR
    room = columns - _TITLE_EDGE
    if room < 1:
        return on + "╭" + "─" * (columns - 2) + "╮" + off
    shown = truncate(box_title, room)
    fill = columns - _TITLE_EDGE + 1 - cell_width(shown)
    t_on, t_off = TITLE_SGR
    return on + "╭─ " + off + t_on + shown + t_off + on + " " + "─" * fill + "╮" + off

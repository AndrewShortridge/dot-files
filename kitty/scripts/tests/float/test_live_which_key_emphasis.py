"""Live: the Which-key popup draws a level in its attributes, cell for cell: keys and a group row's `+` bold magenta,
section headers bold, underlined and bright white, the title with its path bold and bright white, the frame and the
two spaces around the title blue, and the rest in the terminal's default pen.

Each cell is read off kitty's get-text --ansi, its own SGR for the attributes it stores per cell (`kitty/line.c`,
`cell_as_sgr`): what kitty holds, however the binary wrote it. Runs only with WHICH_KEY_LIVE=1 in a Wayland session,
on this checkout's release build of kitty-which-key (run.sh builds it).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from which_key_live import (
    FOCUSED,
    GAP,
    HELD,
    LEADER,
    PREFIX,
    Pen,
    PopupTestCase,
    StyledCell,
    pens_of,
    styled_cells,
)

DEFAULT: Final = Pen()
FRAME: Final = Pen(foreground="4")
TITLE: Final = Pen(bold=True, foreground="15")
HEADER: Final = Pen(bold=True, underline=1, foreground="15")
KEY: Final = Pen(bold=True, foreground="5")


class PopupEmphasisTest(PopupTestCase):
    """The Chord spec copy cut to two headed sections (Tools, Workspaces: plain rows, the group row `+g`, a gutter
    between them) and the test prefix `u` with its rows."""

    def setUp(self) -> None:
        super().setUp()
        self.keep_only(
            '[entry for entry in SPEC if entry.get("section") in ("Tools", "Workspaces") or entry["key"] == "u"]'
        )

    def drawn(self, opened: Callable[[], int]) -> list[list[StyledCell]]:
        """The cells of the popup `opened` shows, once it shows a whole box; the popup closed."""
        popup = opened()
        self.boxed(popup)
        cells = styled_cells(self.kitty, popup)
        self.close(popup)
        return cells

    def prefix(self) -> int:
        """The Leader key, then `u`: the popup's window, once it shows the prefix's level."""
        popup, _handled = self.popup_after([HELD, FOCUSED, LEADER, GAP, PREFIX], "╭─ which-key u ")
        return popup

    def test_the_root_level_draws_its_keys_headers_frame_and_title_in_their_attributes(self) -> None:
        cells = self.drawn(self.open_popup)

        self.assertEqual(pens_of(cells, "╭─ "), [FRAME] * 3)
        self.assertEqual(pens_of(cells, "which-key"), [TITLE] * 9)
        self.assertEqual(pens_of(cells, "Tools"), [HEADER] * 5)
        self.assertEqual(pens_of(cells, "Workspaces"), [HEADER] * 10)
        self.assertEqual(pens_of(cells, "+g"), [KEY] * 2)
        self.assertEqual(pens_of(cells, "  →  +workspaces"), [DEFAULT] * 16)
        self.assertEqual(pens_of(cells, "╰─"), [FRAME] * 2)

    def test_a_prefix_level_draws_its_title_with_the_path_and_its_keys_in_their_attributes(self) -> None:
        cells = self.drawn(self.prefix)

        self.assertEqual(pens_of(cells, "which-key u"), [TITLE] * 11)
        self.assertEqual(pens_of(cells, "E  →  below"), [KEY] + [DEFAULT] * 10)
        self.assertEqual(pens_of(cells, "/  →  slash below"), [KEY] + [DEFAULT] * 16)

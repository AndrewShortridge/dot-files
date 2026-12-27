"""Live: the Which-key popup draws a level of wide characters, combining and spacing marks and emoji (VS16, a skin
tone, a ZWJ family, flags) with every row's right frame edge in one column of kitty's screen and nothing outside the
box, its gutters and separators each in one column, whole or cut to fit.

The level is the Chord spec copy's rows replaced by this module's own (PopupTestCase.keep_only), each description
built of texts kitty 0.51.1 measured (crates/which_key/tests/fixtures/kitty-text-widths.json), one with control
characters and escape sequences, which the popup leaves out. Where the frame's glyphs are is read cell by cell in
kitty's process (which_key_live.screen_cells); the text, with get-text. Runs only with WHICH_KEY_LIVE=1 in a Wayland
session, on this checkout's release build of kitty-which-key (run.sh builds it).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Final, cast

from kitty_float.protocol import BoxSize
from kitty_remote.live_testing import QUIET_S, REPO, poll, screen_text_lines, settled
from which_key_live import (
    FRAME_COLUMNS,
    GUTTER,
    LARGER_FONTS,
    POPUP_S,
    SEPARATOR,
    SMALLER_FONTS,
    PopupTestCase,
    screen_cells,
)

KITTY_WIDTHS: Final = REPO / "crates" / "which_key" / "tests" / "fixtures" / "kitty-text-widths.json"
"""Each text's cells on kitty 0.51.1's screen after a space."""
HEADER: Final = ("日本語", " ", "✓")
"""The header of the level's first section, as texts of KITTY_WIDTHS."""
HEADED: Final = (
    (
        "a",
        (
            "\U0001f468\u200d\U0001f469\u200d\U0001f467",
            "\u2764\ufe0f",
            "\U0001f44d\U0001f3fd",
            "\U0001f1e9\U0001f1ea",
            "\u270c\U0001f3fd",
            "\u231a\ufe0e",
            "\U0001f600",
            "\U0001f9d1\u200d\U0001f4bb",
        ),
    ),
    ("g", ("日本語", " ", "宽字符描述")),
    ("b", ("café", " ", "e\u0301", "a\u0308")),
    ("c", ("\u2764\ufe0f", " ", "\u26a0\ufe0f", " ", "abc")),
    ("d", ("\U0001f44d\U0001f3fd", " ", "\u270c\U0001f3fd")),
)
"""The rows under HEADER, each a key and its description as texts of KITTY_WIDTHS: wide, combining, VS16, skin tone.
The first, the row a narrow box shows, is emoji alone, each text one grapheme cluster, so a cut keeps whole texts."""
HEADERLESS: Final = (
    ("e", ("\U0001f468\u200d\U0001f469\u200d\U0001f467", " ", "\U0001f9d1\u200d\U0001f4bb")),
    ("f", ("\U0001f1e9\U0001f1ea", "\U0001f1eb\U0001f1f7", " ", "abc")),
    ("h", ("\u0915\u093e", " ", "\u0e01\u0e33")),
    ("j", ("\u231a\ufe0e", " ", "1\ufe0f\u20e3", " ", "\U0001f600")),
    ("k", ("tab\there", " ", "esc\x1b[31mred")),
)
"""Rows of no section: ZWJ sequences, flags, spacing marks, VS15 and a keycap, and controls left out."""
LEFT_OUT: Final = re.compile(r"\x1b\[[0-9;]*[@-~]|[\x00-\x1f\x7f-\x9f]")
"""What of these descriptions the popup leaves out: a control sequence, and control characters."""


def kitty_widths() -> dict[str, int]:
    """KITTY_WIDTHS, text to cells."""
    fixture = cast("dict[str, list[dict[str, object]]]", json.loads(KITTY_WIDTHS.read_text()))
    return {cast("str", width["text"]): cast("int", width["cells"]) for width in fixture["widths"]}


def cells(texts: Sequence[str]) -> int:
    """The cells kitty draws `texts` in, one after another: each starts with a character that joins nothing before it."""
    widths = kitty_widths()
    return sum(widths[text] for text in texts)


class PopupTextTest(PopupTestCase):
    descriptions: list[str]
    """Each row's description as the popup draws it whole."""
    widest: int
    """The widest row's cells: a key and the separator are ASCII."""

    def setUp(self) -> None:
        super().setUp()
        entries = [
            {"key": key, "action": f"kitten {self.leaf} {key}", "desc": "".join(desc), **section}
            for rows, section in ((HEADED, {"section": "".join(HEADER)}), (HEADERLESS, {}))
            for key, desc in rows
        ]
        self.keep_only(repr(entries))
        rows = (*HEADED, *HEADERLESS)
        self.descriptions = [LEFT_OUT.sub("", "".join(desc)) for _, desc in rows]
        self.widest = max(len(key) + len(SEPARATOR) + cells(desc) for key, desc in rows)

    def framed_cells(self, popup: int) -> list[list[str]]:
        """The popup's cells once it has asked for its box and shows a whole frame as large as its window, as they
        stay for QUIET_S."""

        def whole() -> list[list[str]] | None:
            if self.asked_box(popup) is None:
                return None
            rows = screen_cells(self.kitty, popup)
            columns, lines = self.kitty.size(popup)
            framed = (
                len(rows) == lines > 2
                and all(len(row) == columns for row in rows)
                and (rows[0][0], rows[-1][0], rows[-1][-1]) == ("╭", "╰", "╯")
            )
            return rows if framed else None

        self.assertIsNotNone(poll(whole, POPUP_S), f"the popup never showed a whole frame: {self.kitty.ls()}")
        rows = settled(whole, QUIET_S)
        assert rows is not None, "the popup's box changed and was not whole"
        return rows

    def assertAligned(self, popup: int) -> list[str]:
        """The popup's box, its window as large as the box it asked for within the largest box: its frame whole, every
        row's right edge in the box's last column after a blank cell, each column's gutter and separator in one
        column of the screen; its lines, as get-text reads them."""
        rows = self.framed_cells(popup)
        columns, lines = self.kitty.size(popup)
        self.assertEqual(self.asked_box(popup), BoxSize(columns, lines), "the box drawn is the box asked for")
        top, *body, bottom = rows
        self.assertEqual(top[-1], "╮")
        self.assertEqual(bottom, ["╰", *["─"] * (columns - 2), "╯"])
        gutters: dict[int, int] = {}
        arrows: dict[int, int] = {}
        for y, row in enumerate(body, 1):
            drawn = "".join(row)
            self.assertEqual((row[0], row[1]), ("│", " "), f"row {y}'s left edge: {drawn}")
            self.assertEqual((row[-2], row[-1]), (" ", "│"), f"row {y}'s right edge: {drawn}")
            at_gutters = [x for x, cell in enumerate(row[1:-1], 1) if cell == "│"]
            for index, x in enumerate(at_gutters):
                self.assertEqual(gutters.setdefault(index, x), x, f"gutter {index} of row {y}: {drawn}")
            for x, cell in enumerate(row):
                if cell == "→":
                    column = sum(gutter < x for gutter in at_gutters)
                    self.assertEqual(
                        arrows.setdefault(column, x), x, f"separator in column {column} of row {y}: {drawn}"
                    )
        screen = screen_text_lines(self.kitty, popup)
        assert screen is not None, "kitty could not read the popup's screen"
        return screen

    def test_a_level_of_wide_characters_combining_marks_and_emoji_draws_aligned_and_whole(self) -> None:
        (pane,) = self.kitty.window_ids()
        self.font_where(
            pane, ("0", *SMALLER_FONTS), lambda area: area.columns - FRAME_COLUMNS >= 2 * self.widest + len(GUTTER)
        )

        popup = self.open_popup()
        screen = self.assertAligned(popup)

        text = "\n".join(screen)
        self.assertTrue(any(GUTTER in line for line in screen[1:-1]), f"one column: {screen}")
        self.assertIn("".join(HEADER), text)
        for description in self.descriptions:
            self.assertIn(description, text, "each description whole, its controls left out")
        self.assertNotIn("\x1b", text)
        self.close(popup)

    def test_on_a_narrow_window_descriptions_are_cut_on_a_character_and_the_frame_stays_aligned(self) -> None:
        (pane,) = self.kitty.window_ids()
        key, texts = HEADED[0]
        first_row = len(key) + len(SEPARATOR) + cells(texts)
        # 5 lines or more: under the frame, the header and row `a` whole; with fewer, `a` gives way to the `…` line.
        self.font_where(
            pane,
            LARGER_FONTS,
            lambda area: 1 + len(SEPARATOR) + 4 <= area.columns - FRAME_COLUMNS < first_row and area.lines >= 5,
        )

        popup = self.open_popup()
        screen = self.assertAligned(popup)

        columns, _ = self.kitty.size(popup)
        room = columns - FRAME_COLUMNS - len(key) - len(SEPARATOR) - len("…")
        kept = next(texts[:end] for end in range(len(texts), -1, -1) if cells(texts[:end]) <= room)
        self.assertLess(len(kept), len(texts), f"the first row is not cut at {columns} columns")
        row = next((line for line in screen if line.startswith(f"│ {key}{SEPARATOR}")), None)
        self.assertEqual(
            row,
            f"│ {key}{SEPARATOR}{''.join(kept)}…{' ' * (room - cells(kept))} │",
            f"emoji cut on a cluster: {screen}",
        )
        self.close(popup)

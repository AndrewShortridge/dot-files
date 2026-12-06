#!/usr/bin/env python3
# Unit tests for scripts/text_cells, the display width every popup and Sidebar
# line is laid out by: widths as kitty draws them (expected values taken from
# kitty 0.51's own wcswidth), cutting with an ellipsis, padding, and widths of
# styled text. Pure; stdlib unittest.
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts"))

from text_cells import cell_width, char_width, fit, pad, strip_sgr, truncate, visible_width


class CharWidthTest(unittest.TestCase):
    def test_widths(self):
        cases = [
            ("a", 1),
            ("你", 2),
            ("→", 1),
            ("Ａ", 2),
            ("\x00", 0),
            ("\x07", 0),
            ("\x7f", 0),  # controls
            ("\u0301", 0),  # combining acute (Mn)
            ("\u093e", 0),  # Devanagari vowel sign aa (Mc)
            ("\u200d", 0),  # zero width joiner (Cf)
        ]
        for char, expected in cases:
            with self.subTest(char=repr(char)):
                self.assertEqual(char_width(char), expected)


class CellWidthTest(unittest.TestCase):
    def test_widths(self):
        cases = [
            ("abc", 3),
            ("你好", 4),
            ("café", 4),  # precomposed é
            ("ＡＢ", 4),  # fullwidth letters
            ("e\u0301", 1),  # decomposed é: base + combining
            ("\u0915\u093e", 1),  # Devanagari "kaa": base + spacing mark
            ("a\u200db", 2),  # joined by a zero width joiner
            ("", 0),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(cell_width(text), expected)


class TruncateTest(unittest.TestCase):
    def test_keeps_text_that_fits(self):
        self.assertEqual(truncate("hello", 10), "hello")
        self.assertEqual(truncate("hello", 5), "hello")

    def test_cuts_with_an_ellipsis(self):
        self.assertEqual(truncate("hello", 3), "he…")

    def test_never_cuts_a_wide_glyph_in_half(self):
        out = truncate("你好世界", 4)
        self.assertEqual(out, "你…")
        self.assertEqual(cell_width(out), 3)

    def test_no_room_gives_nothing(self):
        self.assertEqual(truncate("x", 0), "")
        self.assertEqual(truncate("x", -5), "")
        self.assertEqual(truncate("", 0), "")


class PadAndFitTest(unittest.TestCase):
    def test_pad_fills_to_the_width(self):
        self.assertEqual(pad("你", 4), "你  ")
        self.assertEqual(pad("abc", 3), "abc")

    def test_fit_is_exactly_the_width(self):
        for text in ("", "ab", "你好世界", "e\u0301" * 6):
            for width in range(8):
                with self.subTest(text=text, width=width):
                    self.assertEqual(cell_width(fit(text, width)), width)


class StyledTextTest(unittest.TestCase):
    def test_sgr_escapes_take_no_cells(self):
        styled = "\x1b[1;35ma\x1b[22;39m  →  你"
        self.assertEqual(strip_sgr(styled), "a  →  你")
        self.assertEqual(visible_width(styled), 8)


if __name__ == "__main__":
    unittest.main()

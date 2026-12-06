#!/usr/bin/env python3
# Unit tests for the floating which-key box (kittens/which_key_box): the size
# the kitten asks the float host for, and the framed screen it draws into the
# box it gets. Pure; stdlib unittest, no terminal or kitty.
import os
import sys
import unittest

# repo root (kittens.*) and scripts (kitty_float.*) on sys.path.
_REPO = os.path.join(os.path.dirname(__file__), "..", "..", "..")
sys.path.insert(0, _REPO)
sys.path.insert(1, os.path.join(_REPO, "scripts"))

from kitty_float.protocol import BoxSize  # noqa: E402
from text_cells import strip_sgr, visible_width  # noqa: E402

from kittens.chord_trie import build, sections  # noqa: E402
from kittens.which_key_box import (  # noqa: E402
    FRAME_COLUMNS,
    FRAME_LINES,
    KEY_SGR,
    box_size,
    content_lines,
    content_width,
    render,
    title,
)
from kittens.which_key_layout import layout_sections  # noqa: E402
from kittens.which_key_spec import SPEC as LIVE_SPEC  # noqa: E402

BIG = BoxSize(200, 60)


class BoxSizeTest(unittest.TestCase):
    def test_is_the_content_plus_the_frame(self):
        block = ["a  →  one", "bb  →  two"]
        self.assertEqual(box_size(block, "t", BIG), BoxSize(10 + FRAME_COLUMNS, 2 + FRAME_LINES))

    def test_ignores_sgr_escapes_in_the_width(self):
        styled = ["\x1b[1;35ma\x1b[22;39m  →  one"]
        self.assertEqual(box_size(styled, "t", BIG), box_size(["a  →  one"], "t", BIG))

    def test_widens_for_a_title_longer_than_the_content(self):
        size = box_size(["a"], title(["g", "w", "x"]), BIG)
        top = render(["a"], title(["g", "w", "x"]), size)[0]
        self.assertIn("which-key g w x", top)

    def test_is_clamped_to_the_area(self):
        block = ["x" * 300] * 100
        self.assertEqual(box_size(block, "t", BoxSize(80, 20)), BoxSize(80, 20))


class RenderTest(unittest.TestCase):
    def assertFills(self, lines, size):
        self.assertEqual(len(lines), size.lines)
        self.assertEqual([visible_width(line) for line in lines], [size.columns] * size.lines)

    def test_fills_the_box_exactly_with_a_rounded_frame(self):
        block = ["a  →  one", "bb  →  two"]
        size = box_size(block, "t", BIG)
        lines = render(block, "t", size)
        self.assertFills(lines, size)
        plain = [strip_sgr(line) for line in lines]
        self.assertTrue(plain[0].startswith("╭─ ") and plain[0].endswith("╮"))
        self.assertTrue(plain[-1].startswith("╰") and plain[-1].endswith("╯"))
        self.assertEqual(plain[1], "│ a  →  one  │")

    def test_a_bigger_box_pads_the_content(self):
        size = BoxSize(30, 8)
        lines = render(["a"], "which-key", size)
        self.assertFills(lines, size)

    def test_cuts_content_taller_than_the_box_with_an_ellipsis(self):
        size = BoxSize(20, 5)
        lines = render([str(n) for n in range(10)], "which-key", size)
        self.assertFills(lines, size)
        self.assertEqual([strip_sgr(line)[2:3] for line in lines[1:-1]], ["0", "1", "…"])

    def test_cuts_the_title_to_the_box(self):
        size = BoxSize(10, 3)
        lines = render(["a"], "which-key g w", size)
        self.assertFills(lines, size)
        self.assertIn("…", lines[0])

    def test_a_box_too_small_for_a_frame_shows_the_content_alone(self):
        size = BoxSize(4, 2)
        self.assertEqual(content_width(size), 4)
        self.assertEqual(content_lines(size), 2)
        self.assertEqual(render(["ab"], "which-key", size), ["ab", ""])


class LiveRootTest(unittest.TestCase):
    """The live spec's root, as the kitten lays it out for the box it asks for."""

    def test_the_asked_box_holds_the_whole_root_level(self):
        root = build(LIVE_SPEC)
        for area in (BoxSize(200, 60), BoxSize(120, 40), BoxSize(80, 40)):
            with self.subTest(area=area):
                block = layout_sections(sections(root), content_width(area), key_sgr=KEY_SGR)
                size = box_size(block, title([]), area)
                lines = render(block, title([]), size)
                self.assertEqual(len(lines), size.lines)
                self.assertTrue(all(visible_width(line) == size.columns for line in lines))
                self.assertNotIn("│ … ", "".join(lines), "the root level was cut")


if __name__ == "__main__":
    unittest.main()

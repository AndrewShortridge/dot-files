"""Box placement: anchored at the bottom-right or the top-centre of the tab area inside the margin, clamped, never below 1x1."""

from __future__ import annotations

import unittest

from kitty_float.geometry import Anchor, Box, CellSize, Rect, largest_box, overlaps, place_box
from kitty_float.protocol import BoxSize

CELL = CellSize(8, 16)
# 100x50 cells, not starting at the OS window's origin (a Sidebar dock and the tab bar take the rest).
AREA = Rect(200, 30, 200 + 100 * 8, 30 + 50 * 16)


class PlaceBoxTest(unittest.TestCase):
    def test_anchors_the_requested_box_bottom_right_inside_a_one_cell_margin(self) -> None:
        box = place_box(AREA, CELL, BoxSize(30, 10), margin=1)
        right, bottom = AREA.right - 8, AREA.bottom - 16
        self.assertEqual(box, Box(Rect(right - 30 * 8, bottom - 10 * 16, right, bottom), BoxSize(30, 10)))

    def test_shrinks_a_box_too_big_for_the_area_to_fill_it_inside_the_margin(self) -> None:
        box = place_box(AREA, CELL, BoxSize(500, 70), margin=1)
        self.assertEqual(box.size, BoxSize(98, 48))
        self.assertEqual(box.rect, Rect(AREA.left + 8, AREA.top + 16, AREA.right - 8, AREA.bottom - 16))

    def test_anchors_to_the_area_edge_when_it_is_not_a_whole_number_of_cells(self) -> None:
        area = Rect(0, 0, 100 * 8 + 5, 50 * 16 + 11)
        box = place_box(area, CELL, BoxSize(10, 4), margin=1)
        self.assertEqual((box.rect.right, box.rect.bottom), (area.right - 8, area.bottom - 16))
        self.assertEqual(box.rect.right - box.rect.left, 10 * 8)
        self.assertEqual(box.rect.bottom - box.rect.top, 4 * 16)

    def test_the_margin_gives_way_before_the_box_in_a_small_area(self) -> None:
        area = Rect(0, 0, 2 * 8, 1 * 16)  # 2x1 cells: no room for a margin around even a 1x1 box
        box = place_box(area, CELL, BoxSize(5, 5), margin=1)
        self.assertEqual(box, Box(Rect(0, 0, 8, 16), BoxSize(1, 1)))

    def test_never_shrinks_below_one_cell(self) -> None:
        area = Rect(50, 50, 53, 52)  # smaller than a cell
        box = place_box(area, CELL, BoxSize(3, 3), margin=1)
        self.assertEqual(box.size, BoxSize(1, 1))
        self.assertEqual((box.rect.right, box.rect.bottom), (area.right, area.bottom))

    def test_zero_margin_touches_the_area_corner(self) -> None:
        box = place_box(AREA, CELL, BoxSize(4, 2), margin=0)
        self.assertEqual((box.rect.right, box.rect.bottom), (AREA.right, AREA.bottom))

    def test_largest_box_is_what_a_huge_request_gets(self) -> None:
        self.assertEqual(largest_box(AREA, CELL, margin=1), place_box(AREA, CELL, BoxSize(10**6, 10**6), 1).size)


class TopCentreTest(unittest.TestCase):
    def test_centres_the_box_one_margin_below_the_top(self) -> None:
        box = place_box(AREA, CELL, BoxSize(30, 10), margin=1, anchor=Anchor.TOP_CENTRE)
        left, top = AREA.left + 35 * 8, AREA.top + 16
        self.assertEqual(box, Box(Rect(left, top, left + 30 * 8, top + 10 * 16), BoxSize(30, 10)))

    def test_an_odd_spare_column_goes_to_the_right(self) -> None:
        box = place_box(AREA, CELL, BoxSize(31, 10), margin=1, anchor=Anchor.TOP_CENTRE)
        self.assertEqual(box.rect.left, AREA.left + 34 * 8)

    def test_shrinks_a_box_too_big_for_the_area_inside_the_margin(self) -> None:
        box = place_box(AREA, CELL, BoxSize(500, 70), margin=1, anchor=Anchor.TOP_CENTRE)
        self.assertEqual(
            box, Box(Rect(AREA.left + 8, AREA.top + 16, AREA.right - 8, AREA.bottom - 16), BoxSize(98, 48))
        )

    def test_the_margin_gives_way_before_the_box_in_a_small_area(self) -> None:
        area = Rect(0, 0, 2 * 8, 1 * 16)
        box = place_box(area, CELL, BoxSize(60, 15), margin=1, anchor=Anchor.TOP_CENTRE)
        self.assertEqual(box, Box(Rect(0, 0, 8, 16), BoxSize(1, 1)))

    def test_never_shrinks_below_one_cell(self) -> None:
        area = Rect(50, 50, 53, 52)  # smaller than a cell
        box = place_box(area, CELL, BoxSize(3, 3), margin=1, anchor=Anchor.TOP_CENTRE)
        self.assertEqual(box, Box(Rect(50, 50, 58, 66), BoxSize(1, 1)))


class LargestBoxTest(unittest.TestCase):
    def test_with_no_margin_counts_whole_cells_and_never_less_than_one(self) -> None:
        self.assertEqual(largest_box(AREA, CELL, margin=0), BoxSize(100, 50))
        self.assertEqual(largest_box(Rect(0, 0, 8 * 3 + 7, 16 * 2 + 15), CELL, margin=0), BoxSize(3, 2))
        self.assertEqual(largest_box(Rect(0, 0, 3, 3), CELL, margin=0), BoxSize(1, 1))


class OverlapsTest(unittest.TestCase):
    def test_rects_sharing_a_pixel_overlap_touching_ones_do_not(self) -> None:
        box = Rect(100, 100, 200, 150)
        cases = {
            Rect(0, 0, 101, 101): True,
            Rect(150, 120, 160, 130): True,  # inside
            Rect(0, 0, 400, 400): True,  # around
            Rect(0, 0, 100, 400): False,  # touches the left edge
            Rect(200, 0, 300, 400): False,  # touches the right edge
            Rect(0, 150, 400, 200): False,  # touches the bottom edge
        }
        for rect, expected in cases.items():
            with self.subTest(rect=rect):
                self.assertIs(overlaps(rect, box), expected)
                self.assertIs(overlaps(box, rect), expected)

"""Sidebar rendering: row text, styles, truncation, scrolling and click mapping."""

from __future__ import annotations

import unittest

from kitty_workspaces.cells import cell_width
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.sidebar_view import LineStyle, render


def row(index: int, name: str, tab_count: int = 1, *, active: bool = False) -> WorkspaceRow:
    return WorkspaceRow(name=name, index=index, is_active=active, tab_count=tab_count)


def numbered(count: int, active: int | None = None) -> tuple[WorkspaceRow, ...]:
    return tuple(row(index, f"ws{index}", active=index == active) for index in range(1, count + 1))


class RowTextTest(unittest.TestCase):
    def test_rows_show_number_name_and_tab_count_under_a_header(self) -> None:
        view = render(
            [row(1, "alpha", 2, active=True), row(2, "beta")],
            width=12,
            height=10,
            selected=None,
        )
        self.assertEqual(
            [line.text for line in view.lines],
            ["Workspaces  ", "▸1 alpha   2", " 2 beta    1"],
        )

    def test_numbers_are_right_aligned_to_the_widest(self) -> None:
        view = render(numbered(10), width=10, height=20, selected=None)
        self.assertEqual(view.lines[9].text, "  9 ws9  1")
        self.assertEqual(view.lines[10].text, " 10 ws10 1")

    def test_no_workspaces_shows_a_placeholder(self) -> None:
        view = render([], width=20, height=10, selected=None)
        self.assertEqual([line.style for line in view.lines], [LineStyle.HEADER, LineStyle.EMPTY])
        self.assertEqual(view.lines[1].text, "No open Workspaces  ")


class StyleTest(unittest.TestCase):
    def test_active_and_selected_rows_are_styled_apart(self) -> None:
        rows = [row(1, "a", active=True), row(2, "b"), row(3, "c")]
        cases = {
            None: [LineStyle.ACTIVE_ROW, LineStyle.ROW, LineStyle.ROW],
            1: [LineStyle.ACTIVE_SELECTED_ROW, LineStyle.ROW, LineStyle.ROW],
            3: [LineStyle.ACTIVE_ROW, LineStyle.ROW, LineStyle.SELECTED_ROW],
        }
        for selected, styles in cases.items():
            with self.subTest(selected=selected):
                view = render(rows, width=12, height=10, selected=selected)
                self.assertEqual([line.style for line in view.lines], [LineStyle.HEADER, *styles])


class TruncationTest(unittest.TestCase):
    def test_long_names_are_cut_with_an_ellipsis_keeping_number_and_tab_count(
        self,
    ) -> None:
        rows = [row(1, "kitty-config-dir", 12, active=True)]
        cases = {
            30: "▸1 kitty-config-dir         12",
            19: "▸1 kitty-config… 12",
            10: "▸1 kit… 12",
            8: "▸1 k… 12",
        }
        for width, text in cases.items():
            with self.subTest(width=width):
                self.assertEqual(render(rows, width=width, height=3, selected=None).lines[1].text, text)

    def test_wide_characters_are_never_split(self) -> None:
        rows = [row(1, "漢字テスト", 3)]
        cases = {
            15: " 1 漢字テスト 3",
            10: " 1 漢字… 3",
            11: " 1 漢字…  3",
        }
        for width, text in cases.items():
            with self.subTest(width=width):
                self.assertEqual(render(rows, width=width, height=3, selected=None).lines[1].text, text)

    def test_too_narrow_for_a_name_drops_it_then_cuts_the_line(self) -> None:
        rows = [*numbered(9), row(10, "project", 100)]
        cases = {8: " 10 100 ", 5: " 10 …"}
        for width, text in cases.items():
            with self.subTest(width=width):
                self.assertEqual(render(rows, width=width, height=20, selected=None).lines[10].text, text)

    def test_every_line_fills_exactly_the_width(self) -> None:
        names = (
            "a",
            "kitty-config-dir",
            "漢字テスト",
            "cafe\u0301-workspace",
            "ｆｕｌｌｗｉｄｔｈ",
        )
        rows = [row(index, name, index * 7, active=index == 2) for index, name in enumerate(names, start=1)]
        for width in range(41):
            for workspaces in (rows, []):
                view = render(workspaces, width=width, height=10, selected=1)
                for line in view.lines:
                    with self.subTest(width=width, text=line.text):
                        self.assertEqual(cell_width(line.text), width)


class ScrollTest(unittest.TestCase):
    def visible_numbers(self, rows: tuple[WorkspaceRow, ...], selected: int | None) -> list[int]:
        view = render(rows, width=12, height=4, selected=selected)
        self.assertEqual(len(view.lines), 4)
        return [workspace.index for workspace in view.line_rows if workspace is not None]

    def test_rows_scroll_to_keep_the_selection_visible(self) -> None:
        self.assertEqual(self.visible_numbers(numbered(10, active=1), selected=7), [5, 6, 7])
        self.assertEqual(self.visible_numbers(numbered(10, active=9), selected=2), [1, 2, 3])

    def test_without_a_selection_the_active_workspace_stays_visible(self) -> None:
        self.assertEqual(self.visible_numbers(numbered(10, active=9), selected=None), [7, 8, 9])

    def test_without_selection_or_active_the_list_starts_at_the_top(self) -> None:
        self.assertEqual(self.visible_numbers(numbered(10), selected=None), [1, 2, 3])

    def test_a_one_line_sidebar_shows_only_the_header(self) -> None:
        view = render(numbered(3, active=2), width=12, height=1, selected=2)
        self.assertEqual([line.style for line in view.lines], [LineStyle.HEADER])


class RowAtTest(unittest.TestCase):
    def test_maps_screen_lines_to_the_workspace_shown_there(self) -> None:
        view = render(numbered(10, active=1), width=12, height=4, selected=7)
        self.assertEqual(
            [view.row_at(y) for y in range(-1, 5)],
            [None, None, *numbered(10, active=1)[4:7], None],
        )

    def test_header_and_placeholder_lines_map_to_no_workspace(self) -> None:
        view = render([], width=12, height=4, selected=None)
        self.assertEqual([view.row_at(y) for y in range(4)], [None] * 4)


class ErrorLineTest(unittest.TestCase):
    def test_an_error_sits_under_the_header_above_the_rows_cut_to_the_width(self) -> None:
        view = render(numbered(2, active=1), width=12, height=10, selected=None, error="timed out reading kitty")
        self.assertEqual(
            [(line.text, line.style) for line in view.lines[:2]],
            [("Workspaces  ", LineStyle.HEADER), ("timed out r…", LineStyle.ERROR)],
        )
        self.assertEqual([view.row_at(y) for y in range(4)], [None, None, *numbered(2, active=1)])

    def test_an_error_scrolls_the_rows_into_one_line_less(self) -> None:
        view = render(numbered(10, active=1), width=12, height=4, selected=7, error="timed out")
        self.assertEqual(view.line_rows, (None, None, *numbered(10, active=1)[5:7]))

    def test_an_error_keeps_the_placeholder_below_it(self) -> None:
        view = render([], width=12, height=10, selected=None, error="timed out")
        self.assertEqual([line.style for line in view.lines], [LineStyle.HEADER, LineStyle.ERROR, LineStyle.EMPTY])

    def test_a_short_sidebar_cuts_lines_from_the_bottom(self) -> None:
        for height, styles in ((1, [LineStyle.HEADER]), (2, [LineStyle.HEADER, LineStyle.ERROR])):
            with self.subTest(height=height):
                view = render(numbered(3, active=2), width=12, height=height, selected=2, error="timed out")
                self.assertEqual([line.style for line in view.lines], styles)
                self.assertEqual(view.line_rows, (None,) * height)


if __name__ == "__main__":
    unittest.main()

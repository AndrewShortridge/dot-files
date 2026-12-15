"""Sidebar rendering: row text, styles, truncation, scrolling and click mapping, Repo status lines included."""

from __future__ import annotations

import unittest
from dataclasses import replace

from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus
from kitty_workspaces.sidebar_view import (
    DIRTY_MARK,
    GIT_BRANCH,
    GIT_COMMIT,
    REPO_FORKED,
    UNKNOWN_MARK,
    Line,
    LineStyle,
    Mark,
    MarkStyle,
    render,
)
from text_cells import cell_width


def row(index: int, name: str, tab_count: int = 1, *, active: bool = False) -> WorkspaceRow:
    return WorkspaceRow(name=name, index=index, is_active=active, tab_count=tab_count)


def numbered(count: int, active: int | None = None) -> tuple[WorkspaceRow, ...]:
    return tuple(row(index, f"ws{index}", active=index == active) for index in range(1, count + 1))


def in_repos(rows: tuple[WorkspaceRow, ...]) -> tuple[WorkspaceRow, ...]:
    """`rows`, each with a Workspace repo on branch `b<index>`."""
    return tuple(replace(workspace, repo=RepoStatus(f"b{workspace.index}")) for workspace in rows)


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
        labels = ("main", "command-palette-refactor", "日本語ブランチ", "a1b2c3d", "ｆｕｌｌ")
        with_repos = [
            replace(workspace, repo=RepoStatus(label, detached=index % 2 == 0, linked_worktree=index % 3 == 0))
            for index, (workspace, label) in enumerate(zip(rows, labels, strict=True))
        ]
        for width in range(41):
            for workspaces in (rows, with_repos, []):
                view = render(workspaces, width=width, height=12, selected=1)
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


def status_line(indent: int, glyph: str, label: str, width: int = 24) -> str:
    """A Repo status line: `indent` spaces, the glyph, a space, then the label padded to `width` cells."""
    return " " * indent + glyph + " " + label.ljust(width - indent - 2)


def status_of(repo: RepoStatus, width: int = 24) -> Line:
    """The Repo status line of a Workspace `nvim` numbered 1, in `repo`, at `width`."""
    rows = (replace(row(1, "nvim", 2, active=True), repo=repo),)
    return render(rows, width=width, height=3, selected=None).lines[2]


class RepoStatusLineTest(unittest.TestCase):
    WIDTH = 24

    def test_a_workspace_with_a_repo_status_takes_a_second_line_under_its_name(self) -> None:
        rows = (
            replace(row(1, "kitty-config", 3, active=True), repo=RepoStatus("main")),
            replace(row(2, "nvim", 2), repo=RepoStatus("a1b2c3d", detached=True)),
            replace(row(3, "scratch-api"), is_ad_hoc=True, repo=RepoStatus("feature/x")),
            row(4, "qcgd-code", 2),
        )
        view = render(rows, width=self.WIDTH, height=10, selected=None)
        self.assertEqual(
            [(line.text, line.style) for line in view.lines],
            [
                ("Workspaces              ", LineStyle.HEADER),
                ("▸1 kitty-config        3", LineStyle.ACTIVE_ROW),
                (status_line(3, GIT_BRANCH, "main"), LineStyle.REPO_STATUS),
                (" 2 nvim                2", LineStyle.ROW),
                (status_line(3, GIT_COMMIT, "a1b2c3d"), LineStyle.REPO_STATUS),
                (" 3+scratch-api         1", LineStyle.ROW),
                (status_line(3, GIT_BRANCH, "feature/x"), LineStyle.REPO_STATUS),
                (" 4 qcgd-code           2", LineStyle.ROW),
            ],
        )
        self.assertEqual(view.line_rows, (None, rows[0], rows[0], rows[1], rows[1], rows[2], rows[2], rows[3]))

    def test_a_linked_worktree_leads_with_the_worktree_glyph_unless_detached(self) -> None:
        cases = {
            "a linked worktree": (RepoStatus("side", linked_worktree=True), REPO_FORKED, "side"),
            "a detached linked worktree": (
                RepoStatus("a1b2c3d", detached=True, linked_worktree=True),
                GIT_COMMIT,
                "a1b2c3d",
            ),
            "a main checkout": (RepoStatus("main"), GIT_BRANCH, "main"),
        }
        for name, (status, glyph, label) in cases.items():
            rows = (replace(row(1, "kitty-config", 3, active=True), repo=status),)
            with self.subTest(name):
                lines = render(rows, width=self.WIDTH, height=10, selected=None).lines
                self.assertEqual(lines[2].text, status_line(3, glyph, label))

    def test_only_the_branch_label_is_cut(self) -> None:
        rows = (replace(row(1, "nvim", 2, active=True), repo=RepoStatus("command-palette-refactor")),)
        lines = [line.text for line in render(rows, width=self.WIDTH, height=10, selected=None).lines]
        self.assertEqual(lines[1:], ["▸1 nvim                2", f"   {GIT_BRANCH} command-palette-re…"])

    def test_the_second_line_starts_under_the_name_whatever_the_number_width(self) -> None:
        rows = in_repos(numbered(10))
        lines = [line.text for line in render(rows, width=self.WIDTH, height=30, selected=None).lines]
        self.assertEqual(lines[19:21], [" 10 ws10               1", status_line(4, GIT_BRANCH, "b10")])

    def test_numbering_and_order_are_those_of_one_line_rows(self) -> None:
        rows = numbered(4, active=2)
        mixed = (rows[0], *in_repos(rows[1:3]), rows[3])
        first_lines = [
            line.text
            for line in render(mixed, width=self.WIDTH, height=10, selected=None).lines
            if line.style != LineStyle.REPO_STATUS
        ]
        self.assertEqual(
            first_lines, [line.text for line in render(rows, width=self.WIDTH, height=10, selected=None).lines]
        )

    def test_rows_scroll_by_line_keeping_the_anchor_row_whole(self) -> None:
        rows = in_repos(numbered(10, active=1))
        cases = {  # (height, selected): the Workspace on each line under the header
            (5, 7): [6, 6, 7, 7],
            (4, 7): [7, 7, 8],
            (5, None): [1, 1, 2, 2],
            (5, 10): [9, 9, 10, 10],
        }
        for (height, selected), expected in cases.items():
            with self.subTest(height=height, selected=selected):
                view = render(rows, width=self.WIDTH, height=height, selected=selected)
                self.assertEqual(len(view.lines), height)
                shown = [view.row_at(y) for y in range(1, height)]
                self.assertEqual([workspace.index for workspace in shown if workspace is not None], expected)

    def test_a_click_on_either_line_maps_to_the_workspace(self) -> None:
        rows = (row(1, "alpha"), *in_repos((row(2, "beta"),)), row(3, "gamma"))
        view = render(rows, width=self.WIDTH, height=10, selected=None)
        self.assertEqual([view.row_at(y) for y in range(6)], [None, rows[0], rows[1], rows[1], rows[2], None])


class OperationWordTest(unittest.TestCase):
    WIDTH = 24

    def assertWordMarked(self, line: Line, word: str) -> None:
        """`line` ends in `word`, marked in the operation style."""
        self.assertTrue(line.text.endswith(word), line.text)
        self.assertEqual(line.marks, (Mark(len(line.text) - len(word), len(line.text), MarkStyle.OPERATION),))

    def test_each_word_stays_whole_at_the_right_edge_while_a_long_label_is_cut(self) -> None:
        cases = {
            Operation.REBASE: ("command-pal…", "REBASE"),
            Operation.MERGE: ("command-pale…", "MERGE"),
            Operation.CHERRY_PICK: ("command-palet…", "PICK"),
            Operation.REVERT: ("command-pal…", "REVERT"),
            Operation.BISECT: ("command-pal…", "BISECT"),
        }
        for operation, (label, word) in cases.items():
            with self.subTest(operation=operation):
                line = status_of(RepoStatus("command-palette-refactor", operation=operation))
                self.assertEqual(line.text, f"   {GIT_BRANCH} {label} {word}")
                self.assertEqual(cell_width(line.text), self.WIDTH)
                self.assertEqual(line.style, LineStyle.REPO_STATUS)
                self.assertWordMarked(line, word)

    def test_a_short_label_is_padded_and_the_word_still_ends_the_line(self) -> None:
        cases = {
            "a branch": (RepoStatus("main", operation=Operation.REBASE), status_line(3, GIT_BRANCH, "main", 17)),
            "a detached HEAD": (
                RepoStatus("a1b2c3d", detached=True, operation=Operation.REBASE),
                status_line(3, GIT_COMMIT, "a1b2c3d", 17),
            ),
        }
        for name, (repo, start) in cases.items():
            with self.subTest(name):
                line = status_of(repo)
                self.assertEqual(line.text, start + " REBASE")
                self.assertWordMarked(line, "REBASE")

    def test_a_narrow_sidebar_drops_the_label_before_it_cuts_the_word(self) -> None:
        repo = RepoStatus("command-palette-refactor", operation=Operation.REBASE)
        cases = {
            13: f"   {GIT_BRANCH} … REBASE",
            12: f"   {GIT_BRANCH}  REBASE",
            11: f"   {GIT_BRANCH} REBASE",
        }
        for width, text in cases.items():
            with self.subTest(width=width):
                line = status_of(repo, width)
                self.assertEqual(line.text, text)
                self.assertWordMarked(line, "REBASE")
        for width, text in {10: f"   {GIT_BRANCH} REBA…", 4: "   …"}.items():
            with self.subTest(width=width):
                line = status_of(repo, width)
                self.assertEqual(line.text, text)
                self.assertEqual(line.marks, ())

    def test_no_operation_marks_nothing(self) -> None:
        line = status_of(RepoStatus("command-palette-refactor"))
        self.assertEqual(line.text, f"   {GIT_BRANCH} command-palette-re…")
        self.assertEqual(line.marks, ())


class DirtyMarkTest(unittest.TestCase):
    """The dirty mark `●` and, in its place when git could not tell, the unknown mark `?`: each case in both."""

    WIDTH = 24
    LABEL = "command-palette-refactor"
    MARKS = (
        (Dirty.DIRTY, DIRTY_MARK, MarkStyle.DIRTY),
        (Dirty.UNKNOWN, UNKNOWN_MARK, MarkStyle.UNKNOWN),
    )

    def test_the_mark_stays_whole_at_the_right_edge_after_the_word_while_the_label_is_cut(self) -> None:
        for dirty, glyph, style in self.MARKS:
            with self.subTest(dirty=dirty):
                line = status_of(RepoStatus(self.LABEL, operation=Operation.REBASE, dirty=dirty))
                self.assertEqual(line.text, f"   {GIT_BRANCH} command-p… REBASE {glyph}")
                self.assertEqual(cell_width(line.text), self.WIDTH)
                end = len(line.text)
                self.assertEqual(line.marks, (Mark(end - 8, end - 2, MarkStyle.OPERATION), Mark(end - 1, end, style)))

    def test_the_mark_alone_ends_the_line(self) -> None:
        for dirty, glyph, style in self.MARKS:
            with self.subTest(dirty=dirty):
                line = status_of(RepoStatus(self.LABEL, dirty=dirty))
                self.assertEqual(line.text, f"   {GIT_BRANCH} command-palette-… {glyph}")
                self.assertEqual(cell_width(line.text), self.WIDTH)
                self.assertEqual(line.marks, (Mark(len(line.text) - 1, len(line.text), style),))

                short = status_of(RepoStatus("main", dirty=dirty))
                self.assertEqual(short.text, status_line(3, GIT_BRANCH, "main", 22) + f" {glyph}")

    def test_clean_and_not_yet_checked_draw_what_no_check_draws(self) -> None:
        for operation in (Operation.NONE, Operation.MERGE):
            unchecked = status_of(RepoStatus(self.LABEL, operation=operation))
            for dirty in (Dirty.NOT_YET_CHECKED, Dirty.CLEAN):
                with self.subTest(operation=operation, dirty=dirty):
                    self.assertEqual(status_of(RepoStatus(self.LABEL, operation=operation, dirty=dirty)), unchecked)

    def test_a_narrow_sidebar_drops_the_label_before_it_cuts_word_and_mark(self) -> None:
        for dirty, glyph, style in self.MARKS:
            repo = RepoStatus(self.LABEL, operation=Operation.REBASE, dirty=dirty)
            cases = {
                15: f"   {GIT_BRANCH} … REBASE {glyph}",
                14: f"   {GIT_BRANCH}  REBASE {glyph}",
                13: f"   {GIT_BRANCH} REBASE {glyph}",
            }
            for width, text in cases.items():
                with self.subTest(dirty=dirty, width=width):
                    line = status_of(repo, width)
                    self.assertEqual(line.text, text)
                    self.assertEqual([mark.style for mark in line.marks], [MarkStyle.OPERATION, style])
            for width, text in {12: f"   {GIT_BRANCH} REBASE…", 4: "   …"}.items():
                with self.subTest(dirty=dirty, width=width):
                    line = status_of(repo, width)
                    self.assertEqual(line.text, text)
                    self.assertEqual(line.marks, ())


if __name__ == "__main__":
    unittest.main()

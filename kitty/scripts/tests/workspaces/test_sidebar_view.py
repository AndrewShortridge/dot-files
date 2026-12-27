"""Sidebar rendering: row text, styles, truncation, scrolling and click mapping, Repo status lines and agent marks included."""

from __future__ import annotations

import unittest
from dataclasses import replace

from kitty_workspaces.agent_state import AgentMark, fold
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus
from kitty_workspaces.row_codec import MAX_AGENT_COUNT, decode_rows, encode_rows
from kitty_workspaces.sidebar_view import (
    AGENT_GLYPHS,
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
from kitty_workspaces_agents import AgentState
from test_agent_state import agents
from test_tab_titles import STATE_SYMBOLS, TWO_BLOCKED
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

    def test_a_row_without_a_mark_lays_out_as_before_at_every_width(self) -> None:
        # The first line of an active Ad-hoc Workspace as the Sidebar drew it before marks were kept whole.
        before = (
            "▸9+scratch-api        12",
            "▸9+scratch-api       12",
            "▸9+scratch-api      12",
            "▸9+scratch-api     12",
            "▸9+scratch-api    12",
            "▸9+scratch-api   12",
            "▸9+scratch-api  12",
            "▸9+scratch-api 12",
            "▸9+scratch-a… 12",
            "▸9+scratch-… 12",
            "▸9+scratch… 12",
            "▸9+scratc… 12",
            "▸9+scrat… 12",
            "▸9+scra… 12",
            "▸9+scr… 12",
            "▸9+sc… 12",
            "▸9+s… 12",
            "▸9+… 12",
            "▸9+12 ",
            "▸9+12",
            "▸9+…",
            "▸9…",
            "▸…",
            "…",
        )
        workspace = replace(row(9, "scratch-api", 12, active=True), is_ad_hoc=True)
        for width, text in zip(range(24, 0, -1), before, strict=True):
            with self.subTest(width=width):
                line = render([workspace], width=width, height=3, selected=None).lines[1]
                self.assertEqual(line.text, text)
                self.assertEqual(line.marks, (Mark(2, 3, MarkStyle.AD_HOC),) if width >= 4 else ())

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
        states = tuple(AGENT_GLYPHS)
        with_marks = [
            replace(workspace, agent=AgentMark(states[index % len(states)], (1, 2, 10, MAX_AGENT_COUNT, 1)[index]))
            for index, workspace in enumerate(rows[:2] + with_repos[2:])
        ]
        for width in range(41):
            for workspaces in (rows, with_repos, with_marks, []):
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


def mark_text(mark: AgentMark) -> str:
    """What a row shows of `mark`: its glyph, and after a space its count when above 1."""
    return AGENT_GLYPHS[mark.state] if mark.count == 1 else f"{AGENT_GLYPHS[mark.state]} {mark.count}"


class AgentMarkTest(unittest.TestCase):
    WIDTH = 24
    KITTYS_GLYPHS = {AgentState[word.upper()]: symbol.strip() for word, symbol in STATE_SYMBOLS.items()}
    """kitty 0.51.1's tab symbol for each state, as the live tab test pins it, so the Sidebar and the tab bar agree."""
    KITTYS_TWO_BLOCKED = " ".join(TWO_BLOCKED.split())
    """kitty's tab symbol for two blocked windows, its runs of spaces made one: the glyph, a space, then `2`."""

    STYLES = {
        AgentState.BLOCKED: MarkStyle.AGENT_BLOCKED,
        AgentState.ERROR: MarkStyle.AGENT_ERROR,
        AgentState.WORKING: MarkStyle.AGENT_WORKING,
        AgentState.DONE: MarkStyle.AGENT_DONE,
    }
    """The mark style the terminal adapter colours for each Agent state."""

    def second_line(self, mark: AgentMark) -> str:
        """The text of Workspace `nvim` (numbered 2, three tabs) marked `mark`, under the active `alpha`."""
        marked = replace(row(2, "nvim", 3), agent=mark)
        view = render([row(1, "alpha", active=True), marked], width=self.WIDTH, height=10, selected=None)
        self.assertEqual(cell_width(view.lines[2].text), self.WIDTH)
        return view.lines[2].text

    def assert_marked(self, line: Line, mark: AgentMark, tab_count: int) -> None:
        """`line` ends in `mark`'s glyph (and count), then the tab count, with one Mark on the glyph and count.

        A lone glyph's Mark also takes the space after it, the second cell kitty draws the glyph across.
        """
        self.assert_mark_whole(line, mark)
        (located,) = line.marks
        lone = mark.count == 1
        self.assertEqual(
            line.text[located.end :], f"{tab_count}" if lone else f" {tab_count}", "the tab count keeps the line style"
        )
        self.assertEqual(line.text[located.start - 1], " ", "the space before the mark keeps the line style")

    def test_each_state_marks_its_glyph_and_count_in_a_style_of_its_own(self) -> None:
        self.assertEqual(len(set(self.STYLES.values())), len(self.STYLES))
        names = {"a short name": "nvim", "a wide name cut to fit": "日本語のワークスペース"}
        for state in self.STYLES:
            for count in (1, 2, 10):
                for case, name in names.items():
                    with self.subTest(state=state, count=count, name=case):
                        mark = AgentMark(state, count)
                        view = render([replace(row(1, name, 3), agent=mark)], width=self.WIDTH, height=5, selected=None)
                        self.assert_marked(view.lines[1], mark, 3)

    def test_the_mark_keeps_its_style_on_the_active_and_the_selected_row(self) -> None:
        styles = {
            (False, None): LineStyle.ROW,
            (True, None): LineStyle.ACTIVE_ROW,
            (False, 1): LineStyle.SELECTED_ROW,
            (True, 1): LineStyle.ACTIVE_SELECTED_ROW,
        }
        for count in (1, 2):
            mark = AgentMark(AgentState.DONE, count)
            for (active, selected), style in styles.items():
                with self.subTest(style=style, count=count):
                    marked = replace(row(1, "nvim", 3, active=active), agent=mark)
                    line = render([marked], width=self.WIDTH, height=5, selected=selected).lines[1]
                    self.assertEqual(line.style, style)
                    self.assert_marked(line, mark, 3)

    def agent_marks(self, line: Line) -> list[Mark]:
        """The Marks on `line` in an agent mark's style."""
        return [located for located in line.marks if located.style in self.STYLES.values()]

    def assert_mark_whole(self, line: Line, mark: AgentMark) -> None:
        """`line` has one agent Mark, on `mark`'s glyph and count (a lone glyph's with its second cell), in its style."""
        (located,) = self.agent_marks(line)
        lone = mark.count == 1
        self.assertEqual(line.text[located.start : located.end], f"{mark_text(mark)} " if lone else mark_text(mark))
        self.assertEqual(located.style, self.STYLES[mark.state])

    def test_a_mark_cut_with_the_line_carries_no_style(self) -> None:
        for count in (1, 2):
            mark = AgentMark(AgentState.BLOCKED, count)
            marked = replace(row(1, "nvim", 3), is_ad_hoc=True, agent=mark)
            # The narrowest line that holds marker, number, mark and tab count whole, the name dropped.
            narrowest = len(f" 1+{mark_text(mark)} 3")
            for width in range(1, narrowest):
                with self.subTest(count=count, width=width):
                    line = render([marked], width=width, height=5, selected=None).lines[1]
                    self.assertTrue(line.text.endswith("…"), line.text)
                    self.assertEqual(
                        [located.style for located in line.marks], [MarkStyle.AD_HOC] if width >= len(" 1+…") else []
                    )
            for width, text in {
                narrowest: f" 1+{mark_text(mark)} 3",
                narrowest + 1: f" 1+{mark_text(mark)} 3 ",
            }.items():
                with self.subTest(count=count, width=width):
                    line = render([marked], width=width, height=5, selected=None).lines[1]
                    self.assertEqual(line.text, text)
                    self.assertEqual(line.marks[0], Mark(2, 3, MarkStyle.AD_HOC))
                    self.assertEqual(line.marks[1].start, 3, "the mark follows the + once the name is dropped")
                    self.assert_mark_whole(line, mark)

    def test_a_narrow_sidebar_cuts_the_name_then_drops_it_before_it_cuts_the_mark(self) -> None:
        glyph = AGENT_GLYPHS[AgentState.BLOCKED]
        cut_line = {6: f"▸9+{glyph} …", 5: f"▸9+{glyph}…", 4: "▸9+…", 3: "▸9…", 2: "▸…", 1: "…"}
        cases = {
            1: {
                24: f"▸9+scratch-api      {glyph} 12",
                19: f"▸9+scratch-api {glyph} 12",
                18: f"▸9+scratch-a… {glyph} 12",
                11: f"▸9+sc… {glyph} 12",
                10: f"▸9+s… {glyph} 12",
                9: f"▸9+… {glyph} 12",
                8: f"▸9+{glyph} 12 ",
                7: f"▸9+{glyph} 12",
            }
            | cut_line,
            2: {
                24: f"▸9+scratch-api    {glyph} 2 12",
                21: f"▸9+scratch-api {glyph} 2 12",
                19: f"▸9+scratch-… {glyph} 2 12",
                12: f"▸9+s… {glyph} 2 12",
                11: f"▸9+… {glyph} 2 12",
                10: f"▸9+{glyph} 2 12 ",
                9: f"▸9+{glyph} 2 12",
                8: f"▸9+{glyph} 2 …",
                7: f"▸9+{glyph} 2…",
            }
            | cut_line,
        }
        for count, texts in cases.items():
            mark = AgentMark(AgentState.BLOCKED, count)
            marked = replace(row(9, "scratch-api", 12, active=True), is_ad_hoc=True, agent=mark)
            narrowest = len(f"▸9+{mark_text(mark)} 12")
            for width, text in texts.items():
                with self.subTest(count=count, width=width):
                    line = render([marked], width=width, height=3, selected=None).lines[1]
                    self.assertEqual(line.text, text)
                    if width >= narrowest:
                        self.assert_mark_whole(line, mark)
                    else:
                        self.assertEqual(self.agent_marks(line), [])

    def test_every_width_keeps_marker_number_mark_and_tab_count_whole_or_cuts_the_line(self) -> None:
        names = ("a", "kitty-config-dir", "漢字テスト", "cafe\u0301-workspace")
        for state in self.STYLES:
            for count in (1, 2, 10, MAX_AGENT_COUNT):
                mark = AgentMark(state, count)
                for name in names:
                    for active in (False, True):
                        for ad_hoc in (False, True):
                            marked = replace(row(7, name, 12, active=active), is_ad_hoc=ad_hoc, agent=mark)
                            prefix = f"{'▸' if active else ' '}7{'+' if ad_hoc else ' '}"
                            tail = f"{mark_text(mark)} 12"
                            with self.subTest(state=state, count=count, name=name, active=active, ad_hoc=ad_hoc):
                                for width in range(41):
                                    line = render([marked], width=width, height=3, selected=None).lines[1]
                                    self.assertEqual(cell_width(line.text), width, line.text)
                                    if width >= cell_width(prefix + tail):
                                        self.assert_whole(line, prefix, name, mark)
                                    else:
                                        self.assertTrue(line.text == "" or line.text.endswith("…"), line.text)
                                        self.assertEqual(self.agent_marks(line), [], line.text)

    def assert_whole(self, line: Line, prefix: str, name: str, mark: AgentMark) -> None:
        """`line` is `prefix`, the name whole, cut with `…` or dropped, then `mark` and the tab count at the right edge."""
        self.assertTrue(line.text.startswith(prefix), line.text)
        self.assert_mark_whole(line, mark)
        (located,) = self.agent_marks(line)
        self.assertEqual(line.text[located.start :].rstrip(), f"{mark_text(mark)} 12", "the tab count ends the line")
        shown = line.text[len(prefix) : located.start]
        if shown:
            self.assertTrue(shown.endswith(" "), "a space parts the name from the mark")
            kept = shown[:-1].rstrip()
            self.assertTrue(kept == name or (kept.endswith("…") and name.startswith(kept[:-1])), kept)

    def test_the_repo_status_line_is_the_unmarked_rows_at_every_width(self) -> None:
        repos = (
            RepoStatus("command-palette-refactor"),
            RepoStatus("command-palette-refactor", operation=Operation.REBASE, dirty=Dirty.DIRTY),
            RepoStatus("a1b2c3d", detached=True),
            RepoStatus("main", linked_worktree=True),
        )
        for repo in repos:
            plain = replace(row(1, "kitty-config", 12, active=True), is_ad_hoc=True, repo=repo)
            for count in (1, 2):
                marked = replace(plain, agent=AgentMark(AgentState.BLOCKED, count))
                for width in range(41):
                    with self.subTest(repo=repo, count=count, width=width):
                        self.assertEqual(
                            render([marked], width=width, height=4, selected=None).lines[2],
                            render([plain], width=width, height=4, selected=None).lines[2],
                        )

    def test_both_lines_of_a_marked_row_map_to_its_workspace_at_every_width(self) -> None:
        rows = (
            replace(row(1, "alpha", 2, active=True), agent=AgentMark(AgentState.WORKING, 1)),
            replace(row(2, "beta", 3), repo=RepoStatus("main"), agent=AgentMark(AgentState.BLOCKED, 2)),
            replace(row(3, "gamma", 1), is_ad_hoc=True, agent=AgentMark(AgentState.DONE, MAX_AGENT_COUNT)),
        )
        for width in range(1, 31):
            with self.subTest(width=width):
                view = render(rows, width=width, height=10, selected=None)
                self.assertEqual(
                    [view.row_at(y) for y in range(len(view.lines))], [None, rows[0], rows[1], rows[1], rows[2]]
                )

    def test_each_state_draws_kittys_glyph_left_of_the_tab_count(self) -> None:
        self.assertEqual(dict(AGENT_GLYPHS), self.KITTYS_GLYPHS)
        for state, glyph in self.KITTYS_GLYPHS.items():
            with self.subTest(state=state):
                self.assertEqual(self.second_line(AgentMark(state, 1)), f" 2 {'nvim':<17} {glyph} 3")

    def test_a_count_follows_the_glyph_when_more_than_one_agent_is_in_its_state(self) -> None:
        self.assertEqual(
            self.second_line(AgentMark(AgentState.BLOCKED, 2)), f" 2 {'nvim':<15} {self.KITTYS_TWO_BLOCKED} 3"
        )
        counts = dict.fromkeys(AGENT_GLYPHS, (2,)) | {AgentState.BLOCKED: (3, 10)}
        for state, numbers in counts.items():
            for count in numbers:
                with self.subTest(state=state, count=count):
                    mark = f"{AGENT_GLYPHS[state]} {count}"
                    self.assertEqual(
                        self.second_line(AgentMark(state, count)), f" 2 {'nvim':<{18 - len(mark)}} {mark} 3"
                    )

    def test_two_blocked_agents_draw_the_glyph_and_2_and_one_in_the_most_urgent_state_the_glyph_alone(self) -> None:
        glyph = AGENT_GLYPHS[AgentState.BLOCKED]
        cases = {
            "two blocked, listed apart": (agents("blocked", "done", "blocked"), f" 2 {'nvim':<15} {glyph} 2 3"),
            "one blocked": (agents("blocked"), f" 2 {'nvim':<17} {glyph} 3"),
            "one blocked and three done": (agents("done", "blocked", "done", "done"), f" 2 {'nvim':<17} {glyph} 3"),
        }
        for name, (entries, text) in cases.items():
            with self.subTest(name):
                mark = fold(entries)
                assert mark is not None, f"{name} folds to no mark"
                self.assertEqual(self.second_line(mark), text)

    def test_a_count_above_what_the_row_message_carries_shows_the_largest_it_carries(self) -> None:
        (received,) = decode_rows(encode_rows((replace(row(1, "nvim", 3), agent=AgentMark(AgentState.BLOCKED, 300)),)))
        view = render([received], width=self.WIDTH, height=10, selected=None)
        self.assertEqual(view.lines[1].text, f" 1 {'nvim':<13} {AGENT_GLYPHS[AgentState.BLOCKED]} {MAX_AGENT_COUNT} 3")

    def test_a_row_without_a_mark_reads_as_it_did(self) -> None:
        view = render([row(1, "nvim", 3)], width=self.WIDTH, height=10, selected=None)
        self.assertEqual(view.lines[1].text, f" 1 {'nvim':<19} 3")

    def test_the_name_is_cut_before_the_mark(self) -> None:
        marked = replace(row(1, "a-rather-long-workspace", 12, active=True), agent=AgentMark(AgentState.ERROR, 1))
        view = render([marked], width=self.WIDTH, height=10, selected=None)
        self.assertEqual(view.lines[1].text, f"▸1 a-rather-long-w… {AGENT_GLYPHS[AgentState.ERROR]} 12")
        counted = replace(marked, agent=AgentMark(AgentState.ERROR, 3))
        view = render([counted], width=self.WIDTH, height=10, selected=None)
        self.assertEqual(view.lines[1].text, f"▸1 a-rather-long… {AGENT_GLYPHS[AgentState.ERROR]} 3 12")

    def test_a_marked_row_with_and_without_a_count_keeps_its_ad_hoc_marker_and_repo_status_line(self) -> None:
        glyph = AGENT_GLYPHS[AgentState.DONE]
        for count, first in {1: f" 1+{'scratch-api':<17} {glyph} 2", 2: f" 1+{'scratch-api':<15} {glyph} 2 2"}.items():
            with self.subTest(count=count):
                marked = replace(
                    row(1, "scratch-api", 2),
                    is_ad_hoc=True,
                    repo=RepoStatus("main"),
                    agent=AgentMark(AgentState.DONE, count),
                )
                view = render([marked], width=self.WIDTH, height=10, selected=None)
                self.assertEqual([line.text for line in view.lines[1:]], [first, status_line(3, GIT_BRANCH, "main")])
                agent_mark = Mark(
                    self.WIDTH - (3 if count == 1 else 5), self.WIDTH - (1 if count == 1 else 2), MarkStyle.AGENT_DONE
                )
                self.assertEqual(view.lines[1].marks, (Mark(2, 3, MarkStyle.AD_HOC), agent_mark))
                self.assertEqual(view.line_rows, (None, marked, marked))

    def test_numbering_order_and_selection_are_those_of_unmarked_rows(self) -> None:
        plain = numbered(3, active=2)
        marks = (AgentMark(AgentState.WORKING, 1), None, AgentMark(AgentState.BLOCKED, 1))
        marked = tuple(replace(workspace, agent=mark) for workspace, mark in zip(plain, marks, strict=True))
        for selected in (None, 1, 3):
            with self.subTest(selected=selected):
                with_marks = render(marked, width=self.WIDTH, height=10, selected=selected)
                without = render(plain, width=self.WIDTH, height=10, selected=selected)
                self.assertEqual([line.style for line in with_marks.lines], [line.style for line in without.lines])
                self.assertEqual(
                    [None if r is None else r.index for r in with_marks.line_rows],
                    [None if r is None else r.index for r in without.line_rows],
                )


if __name__ == "__main__":
    unittest.main()

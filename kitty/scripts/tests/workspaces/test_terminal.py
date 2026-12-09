"""Terminal adapter: what one frame puts on screen, and the tty set up and restored around the Sidebar, signals too."""

from __future__ import annotations

import os
import re
import select
import signal
import termios
import unittest
from dataclasses import replace

from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus
from kitty_workspaces.sidebar_view import GIT_BRANCH, LineStyle, MarkStyle, SidebarView, render
from kitty_workspaces.terminal import RESTORE, SETUP, open_terminal, screen_frame
from text_cells import strip_sgr

SYNC_START, SYNC_END, CLEAR = "\x1b[?2026h", "\x1b[?2026l", "\x1b[2J"
# A line: cursor to the start of screen line y, an SGR, the text, then every attribute reset.
LINE = re.compile(r"\x1b\[(\d+);1H\x1b\[([\d;]*)m([^\x1b]*)\x1b\[0m")
ROWS = (
    WorkspaceRow("alpha", 1, is_active=True, tab_count=2),
    WorkspaceRow("beta", 2, is_active=False, tab_count=1, repo=RepoStatus("main")),
)


def drawn_lines(view: SidebarView) -> list[tuple[int, str, str]]:
    """(screen line, SGR parameters, text) of every line the frame of `view` draws."""
    return [(int(y), sgr, text) for y, sgr, text in LINE.findall(screen_frame(view).decode())]


def unmarked(view: SidebarView) -> SidebarView:
    """`view` with no marks on any line: the same text, drawn in each line's style alone."""
    return SidebarView(tuple(replace(line, marks=()) for line in view.lines), view.line_rows)


class ScreenFrameTest(unittest.TestCase):
    def test_clears_and_draws_in_one_synchronized_update(self) -> None:
        data = screen_frame(render(ROWS, width=12, height=5, selected=2)).decode()
        self.assertTrue(data.startswith(SYNC_START))
        self.assertTrue(data.endswith(SYNC_END))
        self.assertLess(data.index(CLEAR), data.index("\x1b[1;1H"))

    def test_draws_every_line_of_the_view_at_its_screen_line(self) -> None:
        view = render(ROWS, width=12, height=5, selected=2)
        self.assertEqual(
            [(y, text) for y, _, text in drawn_lines(view)],
            [(y, line.text) for y, line in enumerate(view.lines, start=1)],
        )

    def test_each_line_style_looks_different(self) -> None:
        views = (
            render(ROWS, width=12, height=5, selected=2),
            render(ROWS, width=12, height=5, selected=1),
            render((), width=12, height=5, selected=None, error="timed out"),
        )
        looks = {
            line.style: sgr for view in views for line, (_, sgr, _) in zip(view.lines, drawn_lines(view), strict=True)
        }
        self.assertEqual(set(looks), set(LineStyle))
        self.assertEqual(len(set(looks.values())), len(LineStyle))

    def test_an_operation_word_is_drawn_in_the_error_colour_on_the_faint_line(self) -> None:
        repo = RepoStatus("main", operation=Operation.REBASE)
        view = render(
            (WorkspaceRow("alpha", 1, is_active=True, tab_count=1, repo=repo),), width=16, height=3, selected=None
        )
        frame = screen_frame(view).decode()
        self.assertIn(f"\x1b[3;1H\x1b[2m   {GIT_BRANCH} main \x1b[22;31mREBASE\x1b[0;2m\x1b[0m", frame)
        plain = unmarked(view)
        self.assertEqual(strip_sgr(frame), strip_sgr(screen_frame(plain).decode()))

    def test_the_dirty_mark_is_drawn_in_the_warning_colour_after_the_word(self) -> None:
        repo = RepoStatus("main", operation=Operation.REBASE, dirty=Dirty.DIRTY)
        view = render(
            (WorkspaceRow("alpha", 1, is_active=True, tab_count=1, repo=repo),), width=18, height=3, selected=None
        )
        frame = screen_frame(view).decode()
        word, mark = "\x1b[22;31mREBASE\x1b[0;2m", "\x1b[22;33m●\x1b[0;2m"
        self.assertIn(f"\x1b[3;1H\x1b[2m   {GIT_BRANCH} main {word} {mark}\x1b[0m", frame)
        self.assertEqual(strip_sgr(frame), strip_sgr(screen_frame(unmarked(view)).decode()))

    def test_the_unknown_mark_is_drawn_muted_where_the_dirty_mark_goes(self) -> None:
        repo = RepoStatus("main", dirty=Dirty.UNKNOWN)
        view = render(
            (WorkspaceRow("alpha", 1, is_active=True, tab_count=1, repo=repo),), width=11, height=3, selected=None
        )
        frame = screen_frame(view).decode()
        self.assertIn(f"\x1b[3;1H\x1b[2m   {GIT_BRANCH} main \x1b[22;2m?\x1b[0;2m\x1b[0m", frame)
        self.assertEqual(strip_sgr(frame), strip_sgr(screen_frame(unmarked(view)).decode()))

    def test_the_colour_marks_look_different_and_the_muted_ones_alike(self) -> None:
        dirty = RepoStatus("main", operation=Operation.REBASE, dirty=Dirty.DIRTY)
        rows = (
            WorkspaceRow("a", 1, True, 1, is_ad_hoc=True, repo=dirty),
            WorkspaceRow("b", 2, False, 1, repo=RepoStatus("main", dirty=Dirty.UNKNOWN)),
        )
        view = render(rows, width=18, height=5, selected=None)
        styles = [mark.style for line in view.lines for mark in line.marks]
        mark_sgrs = re.findall(r"\x1b\[(22;[\d;]*)m", screen_frame(view).decode())
        looks = dict(zip(styles, mark_sgrs, strict=True))
        self.assertEqual(set(looks), set(MarkStyle))
        colours = {looks[MarkStyle.OPERATION], looks[MarkStyle.DIRTY], looks[MarkStyle.AD_HOC]}
        self.assertEqual(len(colours), 3, "error colour, warning colour and muted differ")
        self.assertEqual(looks[MarkStyle.UNKNOWN], looks[MarkStyle.AD_HOC], "the unknown mark is muted like the `+`")


class OpenTerminalTest(unittest.TestCase):
    """Against a pseudo-terminal: the Sidebar's end is the pty's slave, the master reads what it writes."""

    def setUp(self) -> None:
        self.master, self.slave = os.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.path = os.ttyname(self.slave)
        self.mode = termios.tcgetattr(self.slave)

    def written(self) -> bytes:
        data = b""
        while select.select([self.master], [], [], 0.2)[0]:
            data += os.read(self.master, 4096)
        return data

    def test_sets_up_raw_mode_and_restores_the_tty_on_exit(self) -> None:
        with open_terminal(self.path) as terminal:
            lflag = termios.tcgetattr(self.slave)[3]
            self.assertEqual(lflag & (termios.ICANON | termios.ECHO | termios.ISIG), 0)
            view = render(ROWS, width=12, height=5, selected=None)
            terminal.show(view)
            self.assertEqual(self.written(), SETUP + screen_frame(view))
        self.assertEqual(termios.tcgetattr(self.slave), self.mode)
        self.assertEqual(self.written(), RESTORE)

    def test_reads_input_and_reports_the_size(self) -> None:
        termios.tcsetwinsize(self.slave, (10, 24))
        with open_terminal(self.path) as terminal:
            os.write(self.master, b"\x1b[I")
            self.assertEqual(terminal.read(), b"\x1b[I")
            self.assertEqual(terminal.size(), os.terminal_size((24, 10)))

    def test_sigwinch_makes_the_resize_fd_readable_until_drained(self) -> None:
        with open_terminal(self.path) as terminal:
            os.kill(os.getpid(), signal.SIGWINCH)
            self.assertEqual(select.select([terminal.resize_fd], [], [], 1.0)[0], [terminal.resize_fd])
            terminal.drain_resizes()
            self.assertEqual(select.select([terminal.resize_fd], [], [], 0)[0], [])

    def test_sigterm_and_sighup_exit_and_restore_the_tty(self) -> None:
        for signum in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signum.name):
                previous = signal.getsignal(signum)
                with self.assertRaises(SystemExit) as exited, open_terminal(self.path):
                    os.kill(os.getpid(), signum)
                self.assertEqual(exited.exception.code, 128 + signum)
                self.assertEqual(termios.tcgetattr(self.slave), self.mode)
                self.assertTrue(self.written().endswith(RESTORE))
                self.assertIs(signal.getsignal(signum), previous)


if __name__ == "__main__":
    unittest.main()

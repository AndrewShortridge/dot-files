"""Terminal adapter: what one frame puts on screen, and the tty set up and restored around the Sidebar, signals too."""

from __future__ import annotations

import os
import re
import select
import signal
import termios
import unittest
from dataclasses import replace

from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus
from kitty_workspaces.sidebar_view import AGENT_GLYPHS, GIT_BRANCH, LineStyle, MarkStyle, SidebarView, render
from kitty_workspaces.terminal import RESTORE, SETUP, open_terminal, screen_frame
from kitty_workspaces_agents import AgentState
from test_tab_titles import STATE_COLOURS

SYNC_START, SYNC_END, CLEAR = "\x1b[?2026h", "\x1b[?2026l", "\x1b[2J"
SGR = re.compile(r"\x1b\[[0-9;]*m")
"""An SGR (colour and style) escape."""
# A line: cursor to the start of screen line y, an SGR, the text, then every attribute reset.
LINE = re.compile(r"\x1b\[(\d+);1H\x1b\[([\d;]*)m([^\x1b]*)\x1b\[0m")
ROWS = (
    WorkspaceRow("alpha", 1, is_active=True, tab_count=2),
    WorkspaceRow("beta", 2, is_active=False, tab_count=1, repo=RepoStatus("main")),
)


def drawn_lines(view: SidebarView) -> list[tuple[int, str, str]]:
    """(screen line, SGR parameters, text) of every line the frame of `view` draws."""
    return [(int(y), sgr, text) for y, sgr, text in LINE.findall(screen_frame(view).decode())]


def strip_sgr(text: str) -> str:
    """`text` without its SGR escapes."""
    return SGR.sub("", text)


def unmarked(view: SidebarView) -> SidebarView:
    """`view` with no marks on any line: the same text, drawn in each line's style alone."""
    return SidebarView(tuple(replace(line, marks=()) for line in view.lines), view.line_rows)


def state_colour(state: AgentState) -> str:
    """The SGR foreground of `state`'s palette slot, the one kitty's tab bar draws the state's symbol in."""
    return str(30 + int(STATE_COLOURS[state.name.lower()].removeprefix("color")))


def marked(state: AgentState, count: int = 1, *, active: bool = False) -> WorkspaceRow:
    """Workspace `nvim` (numbered 1, three tabs) with an agent mark of `count` Agents in `state`."""
    return WorkspaceRow("nvim", 1, is_active=active, tab_count=3, agent=AgentMark(state, count))


def drawn_and_tail(glyph: str) -> dict[int, tuple[str, str]]:
    """For 1 and 2 Agents, the part of `marked`'s line drawn in the mark's look and the tab count after it.

    A lone glyph's look takes the space after it, the second cell kitty draws the glyph across.
    """
    return {1: (f"{glyph} ", "3"), 2: (f"{glyph} 2", " 3")}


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
        rows += tuple(
            replace(marked(state), index=index) for index, state in enumerate(AGENT_GLYPHS, start=len(rows) + 1)
        )
        view = render(rows, width=18, height=10, selected=None)
        styles = [mark.style for line in view.lines for mark in line.marks]
        mark_sgrs = re.findall(r"\x1b\[(22;[\d;]*)m", screen_frame(view).decode())
        looks = dict(zip(styles, mark_sgrs, strict=True))
        self.assertEqual(set(looks), set(MarkStyle))
        colours = {looks[MarkStyle.OPERATION], looks[MarkStyle.DIRTY], looks[MarkStyle.AD_HOC]}
        self.assertEqual(len(colours), 3, "error colour, warning colour and muted differ")
        self.assertEqual(looks[MarkStyle.UNKNOWN], looks[MarkStyle.AD_HOC], "the unknown mark is muted like the `+`")
        agent_colours = {looks[MarkStyle.AGENT_BLOCKED], looks[MarkStyle.AGENT_WORKING], looks[MarkStyle.AGENT_DONE]}
        self.assertEqual(len(agent_colours), 3, "blocked, working and done differ")
        self.assertEqual(looks[MarkStyle.AGENT_ERROR], looks[MarkStyle.AGENT_BLOCKED], "error is the red of blocked")

    def test_each_agent_mark_is_drawn_in_its_state_colour_and_the_line_style_resumes(self) -> None:
        for state, glyph in AGENT_GLYPHS.items():
            for count, (drawn, tail) in drawn_and_tail(glyph).items():
                with self.subTest(state=state, count=count):
                    view = render((marked(state, count, active=True),), width=16, height=3, selected=None)
                    frame = screen_frame(view).decode()
                    name = f"{'nvim':<{16 - len('▸1 ') - len(f' {drawn}{tail}')}}"
                    self.assertIn(
                        f"\x1b[2;1H\x1b[1;34m▸1 {name} \x1b[22;27;{state_colour(state)}m{drawn}\x1b[0;1;34m{tail}\x1b[0m",
                        frame,
                    )
                    self.assertEqual(strip_sgr(frame), strip_sgr(screen_frame(unmarked(view)).decode()))

    def test_an_agent_mark_keeps_its_colour_on_a_selected_row(self) -> None:
        for active, bar in {False: "7", True: "1;34;7"}.items():
            for state, glyph in AGENT_GLYPHS.items():
                for count, (drawn, tail) in drawn_and_tail(glyph).items():
                    with self.subTest(active=active, state=state, count=count):
                        view = render((marked(state, count, active=active),), width=16, height=3, selected=1)
                        match = re.search(
                            rf"\x1b\[{re.escape(bar)}m[ ▸]1 nvim +"
                            rf"\x1b\[([\d;]+)m{drawn}\x1b\[0;{re.escape(bar)}m{tail}\x1b\[0m",
                            screen_frame(view).decode(),
                        )
                        assert match is not None, (
                            "the bar, the mark (with the cell kitty draws a lone glyph across) in a look of its own,"
                            " then the bar again at the tab count"
                        )
                        params = match.group(1).split(";")
                        self.assertIn("27", params, "out of reverse video, so its colour is not a block behind it")
                        self.assertEqual(params[-1], state_colour(state))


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

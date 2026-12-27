"""Terminal adapter: the Sidebar's tty in raw mode, the escape codes it draws with, and the signals that concern it.

`with open_terminal(path) as terminal:` switches the tty to raw mode on the
alternate screen, with the cursor hidden, autowrap off, buttons-only SGR mouse
reporting, focus reporting and kitty's keyboard protocol in "disambiguate"
mode (terminal_input). Leaving the block undoes all of it, also when SIGTERM
or SIGHUP (kitty closing the dock) ends the Sidebar: both exit through
SystemExit. SIGWINCH makes `resize_fd` readable (a self-pipe), so the event
loop learns about resizes in its select().

Styles use SGR attributes and the terminal's own palette colours, never RGB.
A Repo status line is drawn faint whatever its row's style, so a selected or
active Workspace still shows one line in its colours. A line's marks are
drawn on top of its style, which resumes after each: the Ad-hoc `+` faint
and never bold; the agent mark, glyph and count, in its Agent state's
colour (blocked and error palette red, working palette yellow, done
palette blue) and out of reverse video, with the cell kitty draws a lone
glyph across, so on a selected row it keeps its colour instead of becoming
a block of it, the bar resuming after it; on
the faint Repo status line, at normal intensity, the
operation word in the error colour (palette red) and the dirty mark `●` in
the warning colour (palette yellow), while the unknown mark `?`, in the
dirty mark's place, stays faint like the `+`.

`set_user_var` sets one of kitty's user vars on the Sidebar's own window
(OSC 1337 SetUserVar), the one way the Sidebar tells kitty's watcher
something (nudge.LISTENING_VAR).
"""

from __future__ import annotations

import base64
import os
import signal
import termios
import tty
from collections.abc import Generator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from types import FrameType
from typing import Final

from kitty_workspaces.sidebar_view import Line, LineStyle, MarkStyle, SidebarView

SETUP: Final = (
    b"\x1b[?1049h"  # alternate screen
    b"\x1b[>1u"  # push kitty keyboard flags: disambiguate escape codes
    b"\x1b[?25l"  # hide cursor
    b"\x1b[?7l"  # no autowrap
    b"\x1b[?1000h"  # mouse: button presses and releases
    b"\x1b[?1006h"  # mouse: SGR encoding
    b"\x1b[?1004h"  # focus in/out reports
)
RESTORE: Final = b"\x1b[?1004l\x1b[?1006l\x1b[?1000l\x1b[?7h\x1b[?25h\x1b[<u\x1b[0m\x1b[?1049l"
_SGR: Final = {
    LineStyle.HEADER: "1",
    LineStyle.ROW: "",
    LineStyle.ACTIVE_ROW: "1;34",
    LineStyle.SELECTED_ROW: "7",
    LineStyle.ACTIVE_SELECTED_ROW: "1;34;7",
    LineStyle.EMPTY: "2;3",
    LineStyle.ERROR: "31",
    LineStyle.REPO_STATUS: "2",
}
_MUTED_MARK_SGR: Final = "22;2"
"""The faint look of the ad hoc `+` and the unknown `?`, which stay alike."""
_RED_AGENT_MARK_SGR: Final = "22;27;31"
"""The red of the blocked and the error agent mark, which stay alike."""
_MARK_SGR: Final = {
    MarkStyle.AD_HOC: _MUTED_MARK_SGR,
    MarkStyle.OPERATION: "22;31",
    MarkStyle.DIRTY: "22;33",
    MarkStyle.UNKNOWN: _MUTED_MARK_SGR,
    MarkStyle.AGENT_BLOCKED: _RED_AGENT_MARK_SGR,
    MarkStyle.AGENT_ERROR: _RED_AGENT_MARK_SGR,
    MarkStyle.AGENT_WORKING: "22;27;33",
    MarkStyle.AGENT_DONE: "22;27;34",
}
"""A mark's look on top of its line's: `22` first drops the line's bold or faint, `27` its reverse video.

The agent marks leave reverse video because under it their colour would
fill the cells behind a glyph in the background colour, and a done mark
would vanish into the active selected row's blue bar. The cell after a lone
glyph, which takes the glyph's colour in kitty, leaves the bar with it: the
view's Mark covers it.
"""


def screen_frame(view: SidebarView) -> bytes:
    """One full screen of `view`, drawn as a single synchronized update."""
    lines = "".join(f"\x1b[{y};1H{_styled(line)}\x1b[0m" for y, line in enumerate(view.lines, start=1))
    return f"\x1b[?2026h\x1b[0m\x1b[2J{lines}\x1b[?2026l".encode()


def _styled(line: Line) -> str:
    sgr = _SGR[line.style]
    if not line.marks:
        return f"\x1b[{sgr}m{line.text}"
    text = line.text
    parts = [f"\x1b[{sgr}m"]
    done = 0
    for mark in line.marks:
        parts.append(text[done : mark.start])
        parts.append(f"\x1b[{_MARK_SGR[mark.style]}m{text[mark.start : mark.end]}\x1b[0;{sgr}m")
        done = mark.end
    parts.append(text[done:])
    return "".join(parts)


@dataclass(frozen=True, slots=True)
class Terminal:
    input_fd: int
    """The tty, also written to."""
    resize_fd: int
    """Readable after a SIGWINCH; `drain_resizes()` once handled."""

    def read(self) -> bytes:
        """What is available of the input; b"" once the tty is closed."""
        return os.read(self.input_fd, 4096)

    def drain_resizes(self) -> None:
        with suppress(BlockingIOError):
            while os.read(self.resize_fd, 64):
                pass

    def size(self) -> os.terminal_size:
        return os.get_terminal_size(self.input_fd)

    def show(self, view: SidebarView) -> None:
        """Replace what the screen shows with `view`."""
        _write_all(self.input_fd, screen_frame(view))

    def set_user_var(self, name: str, value: str) -> None:
        """Set kitty's user var `name` to `value` on the Sidebar's window."""
        _write_all(self.input_fd, user_var_sequence(name, value))


def user_var_sequence(name: str, value: str) -> bytes:
    """The escape sequence that sets kitty's user var `name` to `value` on the window it is written to."""
    return b"\x1b]1337;SetUserVar=" + name.encode() + b"=" + base64.b64encode(value.encode()) + b"\x07"


@contextmanager
def open_terminal(path: str) -> Generator[Terminal, None, None]:
    """The tty at `path` (normally the controlling terminal, os.ctermid()), set up for the Sidebar while in use."""
    with ExitStack() as stack:
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        stack.callback(os.close, fd)
        resize_read, resize_write = os.pipe()
        for pipe_end in (resize_read, resize_write):
            stack.callback(os.close, pipe_end)
            os.set_blocking(pipe_end, False)
        stack.enter_context(_signals_routed(resize_write))
        stack.enter_context(_sidebar_mode(fd))
        yield Terminal(input_fd=fd, resize_fd=resize_read)


@contextmanager
def _signals_routed(resize_write: int) -> Generator[None, None, None]:
    handlers = {signal.SIGWINCH: _wake_up, signal.SIGTERM: _exit, signal.SIGHUP: _exit}
    saved_handlers = {signum: signal.signal(signum, handler) for signum, handler in handlers.items()}
    saved_wakeup_fd = signal.set_wakeup_fd(resize_write, warn_on_full_buffer=False)
    try:
        yield
    finally:
        signal.set_wakeup_fd(saved_wakeup_fd)
        for signum, handler in saved_handlers.items():
            signal.signal(signum, handler)


@contextmanager
def _sidebar_mode(fd: int) -> Generator[None, None, None]:
    saved_mode = termios.tcgetattr(fd)
    tty.setraw(fd, termios.TCSADRAIN)
    try:
        _write_all(fd, SETUP)
        yield
    finally:
        # After SIGHUP the tty is gone and restoring it fails: nothing is left to restore then.
        with suppress(OSError):
            _write_all(fd, RESTORE)
        with suppress(termios.error):
            termios.tcsetattr(fd, termios.TCSADRAIN, saved_mode)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def _wake_up(signum: int, frame: FrameType | None) -> None:
    """A Python-level handler, so the signal wakes the loop through the wakeup fd instead of being ignored."""


def _exit(signum: int, frame: FrameType | None) -> None:
    raise SystemExit(128 + signum)

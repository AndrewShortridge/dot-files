"""Terminal adapter: the Sidebar's tty in raw mode, the escape codes it draws with, and the signals that concern it.

`with open_terminal(path) as terminal:` switches the tty to raw mode on the
alternate screen, with the cursor hidden, autowrap off, buttons-only SGR mouse
reporting, focus reporting and kitty's keyboard protocol in "disambiguate"
mode (terminal_input). Leaving the block undoes all of it, also when SIGTERM
or SIGHUP (kitty closing the dock) ends the Sidebar: both exit through
SystemExit. SIGWINCH makes `resize_fd` readable (a self-pipe), so the event
loop learns about resizes in its select().

Styles use SGR attributes and the terminal's own palette colours, never RGB.
"""

from __future__ import annotations

import os
import signal
import termios
import tty
from collections.abc import Generator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from types import FrameType
from typing import Final

from kitty_workspaces.sidebar_view import LineStyle, SidebarView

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
}


def screen_frame(view: SidebarView) -> bytes:
    """One full screen of `view`, drawn as a single synchronized update."""
    lines = "".join(
        f"\x1b[{y};1H\x1b[{_SGR[line.style]}m{line.text}\x1b[0m" for y, line in enumerate(view.lines, start=1)
    )
    return f"\x1b[?2026h\x1b[0m\x1b[2J{lines}\x1b[?2026l".encode()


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

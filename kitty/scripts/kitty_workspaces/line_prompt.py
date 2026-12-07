"""Line prompt: the create and close use cases' Prompt on a tty in canonical mode, where Esc cancels the line.

The kernel's line discipline edits the line (Backspace, Ctrl+U, Ctrl+W) and
echoes it. Esc is made an extra end-of-line character (VEOL), so it hands
over the line at once, unfinished: a line that does not end in Enter is
cancelled. That covers Ctrl+D (end of file) and keys that send an escape
sequence, such as the arrows; Ctrl+C cancels too.
"""

from __future__ import annotations

import os
import termios
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from typing import Final

_ESC: Final = b"\x1b"
_MAX_LINE: Final = 4096
"""The longest line canonical mode hands over (Linux N_TTY_BUF_SIZE)."""


@dataclass(frozen=True, slots=True)
class LinePrompt:
    fd: int
    """The tty, read and written."""

    def ask(self, question: str) -> str | None:
        _write_all(self.fd, question.encode())
        try:
            line = os.read(self.fd, _MAX_LINE)
        except KeyboardInterrupt:
            line = b""
        if not line.endswith(b"\n"):
            _write_all(self.fd, b"\n")  # the echo left the cursor on the cancelled line
            return None
        return line[:-1].decode(errors="replace")

    def tell(self, message: str) -> None:
        _write_all(self.fd, f"{message}\n".encode())


@contextmanager
def open_prompt(path: str) -> Generator[LinePrompt]:
    """The tty at `path` (normally the controlling terminal, os.ctermid()) as a prompt; its mode restored after."""
    with ExitStack() as stack:
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        stack.callback(os.close, fd)
        saved_mode = termios.tcgetattr(fd)
        mode = termios.tcgetattr(fd)
        mode[3] |= termios.ICANON | termios.ECHO | termios.ISIG
        mode[6][termios.VEOL] = _ESC
        termios.tcsetattr(fd, termios.TCSANOW, mode)
        stack.callback(termios.tcsetattr, fd, termios.TCSADRAIN, saved_mode)
        yield LinePrompt(fd)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]

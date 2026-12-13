"""Nudge channel: kitty's watcher pushes this kitty's Sidebar its Workspace rows.

A push is one datagram on an abstract unix socket named after the user and
the kitty process, so each kitty reaches only its own Sidebar. The datagram
is one row message (row_codec): the whole list of rows, so the Sidebar only
needs the latest one it has. Sending never blocks, and costs one refused
datagram when no Sidebar listens.

The watcher does not resend rows it already pushed, so a push sent while a
new Sidebar was still starting would be lost for good. Once a Sidebar
listens, it sets the user var LISTENING_VAR on its own window, and the
watcher's `on_set_user_var` pushes it the rows again.
"""

from __future__ import annotations

import socket
from contextlib import suppress
from typing import Final

from kitty_remote.client import NOBODY_LISTENING

from kitty_workspaces.row_codec import MAX_MESSAGE_BYTES

# Nobody is listening (no Sidebar), or the Sidebar's queue is full: it has stopped reading for minutes.
_UNHEARD = (*NOBODY_LISTENING, BlockingIOError)
# One socket for every push this process sends: a push then costs one syscall.
_SENDER: Final = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
LISTENING_VAR: Final = "kitty_sidebar_listening"
"""The user var a Sidebar sets on its own window once it listens for pushes."""


def nudge_address(uid: int, kitty_pid: int) -> str:
    """Abstract-namespace address of the Sidebar of kitty `kitty_pid`; the namespace is host-wide, hence the uid."""
    return f"\0kitty-sidebar-{uid}-{kitty_pid}"


def send_rows(uid: int, kitty_pid: int, message: bytes) -> None:
    """Push the row message to the Sidebar of kitty `kitty_pid`, if there is one; never blocks."""
    with suppress(*_UNHEARD):
        _SENDER.sendto(message, nudge_address(uid, kitty_pid))


class RowReceiver:
    """The Sidebar's end of the channel; poll `fileno()` for readability, then `drain()`."""

    def __init__(self, uid: int, kitty_pid: int) -> None:
        """Listen for kitty `kitty_pid`'s pushes; OSError if another Sidebar already does."""
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            self._sock.bind(nudge_address(uid, kitty_pid))
        except OSError:
            self._sock.close()
            raise
        self._sock.setblocking(False)

    def fileno(self) -> int:
        return self._sock.fileno()

    def drain(self) -> bytes | None:
        """Read every pending message without blocking; the last one, None when there was none.

        A datagram longer than any row message comes back longer than MAX_MESSAGE_BYTES, so decoding refuses it.
        """
        latest = None
        with suppress(BlockingIOError):
            while True:
                latest = self._sock.recv(MAX_MESSAGE_BYTES + 1)
        return latest

    def close(self) -> None:
        self._sock.close()

"""Nudge channel: kitty's watcher tells the Sidebar that its Workspace list may be stale.

A nudge is one empty-content datagram on an abstract unix socket named after
the user and the kitty process, so each kitty reaches only its own Sidebar.
Nudges carry no data: the Sidebar answers a burst of them with one refresh
over remote control, once the burst is over (Debouncer).
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Final

from kitty_remote.client import NOBODY_LISTENING

# Nobody is listening (no Sidebar), or the Sidebar's queue is full and already holds a nudge.
_UNHEARD = (*NOBODY_LISTENING, BlockingIOError)
# One socket for every nudge this process sends: a nudge then costs one syscall.
_SENDER: Final = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)


def nudge_address(uid: int, kitty_pid: int) -> str:
    """Abstract-namespace address of the Sidebar of kitty `kitty_pid`; the namespace is host-wide, hence the uid."""
    return f"\0kitty-sidebar-{uid}-{kitty_pid}"


def send_nudge(uid: int, kitty_pid: int) -> None:
    """Nudge the Sidebar of kitty `kitty_pid`, if there is one; never blocks."""
    with suppress(*_UNHEARD):
        _SENDER.sendto(b"", nudge_address(uid, kitty_pid))


class NudgeReceiver:
    """The Sidebar's end of the channel; poll `fileno()` for readability, then `drain()`."""

    def __init__(self, uid: int, kitty_pid: int) -> None:
        """Listen for kitty `kitty_pid`'s nudges; OSError if another Sidebar already does."""
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            self._sock.bind(nudge_address(uid, kitty_pid))
        except OSError:
            self._sock.close()
            raise
        self._sock.setblocking(False)

    def fileno(self) -> int:
        return self._sock.fileno()

    def drain(self) -> int:
        """Read every pending nudge without blocking; returns how many there were."""
        count = 0
        with suppress(BlockingIOError):
            while True:
                self._sock.recv(1)
                count += 1
        return count

    def close(self) -> None:
        self._sock.close()


@dataclass(slots=True)
class Debouncer:
    """Decides when a burst of nudges is over: `quiet_s` seconds without a nudge, or `max_wait_s` after its first.

    The cap keeps a steady stream of nudges from postponing the refresh forever.
    """

    quiet_s: float
    max_wait_s: float
    clock: Callable[[], float]
    _first_nudge: float | None = field(default=None, init=False)
    _last_nudge: float = field(default=0.0, init=False)

    def nudged(self) -> None:
        now = self.clock()
        if self._first_nudge is None:
            self._first_nudge = now
        self._last_nudge = now

    def wait_s(self) -> float | None:
        """Seconds until the pending burst is over (a poll timeout); None when no burst is pending."""
        deadline = self._deadline()
        return None if deadline is None else max(0.0, deadline - self.clock())

    def burst_over(self) -> bool:
        """True once per burst, as soon as it is over: time to refresh."""
        deadline = self._deadline()
        if deadline is None or self.clock() < deadline:
            return False
        self._first_nudge = None
        return True

    def _deadline(self) -> float | None:
        if self._first_nudge is None:
            return None
        return min(self._last_nudge + self.quiet_s, self._first_nudge + self.max_wait_s)

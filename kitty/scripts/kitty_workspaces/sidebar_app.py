"""The Sidebar's event loop and composition root (scripts/sidebar.py); what it does lives in kitty_workspaces.sidebar.

Runs as the program of the Sidebar dock (sidebar_dock) and talks to its own
kitty over remote control ($KITTY_LISTEN_ON). It never polls: the Sidebar
re-reads the Workspaces on startup and once a burst of nudges from the
Workspace watcher is over; input and resizes only redraw it.

The dock closes with the Sidebar, taking its stderr along, so a Sidebar that
cannot run says why in <cache>/kitty-workspaces/sidebar.log and exits 1.
"""

from __future__ import annotations

import errno
import os
import select
import sys
import time
import traceback
from contextlib import closing, suppress
from pathlib import Path
from typing import Final, Protocol

from kitty_remote.client import KittyRemoteControl, RemoteControlError

from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.nudge import Debouncer, NudgeReceiver
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_view import SidebarView
from kitty_workspaces.terminal import open_terminal
from kitty_workspaces.terminal_input import InputDecoder
from kitty_workspaces.transports import SocketTransport

NUDGE_QUIET_S: Final = 0.03
NUDGE_MAX_WAIT_S: Final = 0.1
# A Sidebar moved here (`g b`/`g f` in another OS window) starts while the one closed there may still listen.
LISTEN_WAIT_S: Final = 0.2
_LISTEN_POLL_S: Final = 0.02
# Remote control that did not get through: a timeout, a lost connection, or kitty refusing the command.
_KITTY_UNREACHED: Final = (OSError, RemoteControlError)
_PROG: Final = "sidebar.py"


class Screen(Protocol):
    """The Sidebar's terminal as the event loop uses it (terminal.Terminal)."""

    @property
    def input_fd(self) -> int: ...
    @property
    def resize_fd(self) -> int: ...
    def read(self) -> bytes: ...
    def drain_resizes(self) -> None: ...
    def size(self) -> os.terminal_size: ...
    def show(self, view: SidebarView) -> None: ...


def run(sidebar: Sidebar, screen: Screen, nudges: NudgeReceiver, debouncer: Debouncer) -> None:
    """Show the Sidebar until its tty closes, redrawing after every event."""
    decoder = InputDecoder()
    sidebar.start()
    _show(sidebar, screen)
    while True:
        readable, _, _ = select.select([screen.input_fd, screen.resize_fd, nudges], [], [], debouncer.wait_s())
        if screen.input_fd in readable:
            data = screen.read()
            if not data:
                return
            for event in decoder.feed(data):
                sidebar.handle(event)
        if screen.resize_fd in readable:
            screen.drain_resizes()
        if nudges in readable and nudges.drain():
            debouncer.nudged()
        if debouncer.burst_over():
            sidebar.refresh()
        _show(sidebar, screen)


def _show(sidebar: Sidebar, screen: Screen) -> None:
    size = screen.size()
    screen.show(sidebar.view(size.columns, size.lines))


def listen_for_nudges(uid: int, kitty_pid: int, wait_s: float = LISTEN_WAIT_S) -> NudgeReceiver:
    """The nudge channel of kitty `kitty_pid`, waiting up to `wait_s` for a closing Sidebar to let go of it.

    OSError when another Sidebar still listens after that.
    """
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return NudgeReceiver(uid, kitty_pid)
        except OSError as error:
            if error.errno != errno.EADDRINUSE or time.monotonic() >= deadline:
                raise
        time.sleep(_LISTEN_POLL_S)


def main() -> int:
    """Run the Sidebar in its dock."""
    try:
        address = os.environ["KITTY_LISTEN_ON"]
        window_id = int(os.environ["KITTY_WINDOW_ID"])
        kitty_pid = int(os.environ["KITTY_PID"])
    except KeyError as missing:
        _report(
            f"${missing.args[0]} is not set: run it as the Sidebar dock of a kitty with remote control"
            " (listen_on), e.g. `kitten scripts/workspace_kitten.py sidebar-toggle`"
        )
        return 1
    try:
        nudges = listen_for_nudges(os.getuid(), kitty_pid)
    except OSError as error:
        _report(f"kitty {kitty_pid} already has a Sidebar ({error})")
        return 1
    workspaces = KittyWorkspaces(SocketTransport(address, KittyRemoteControl()))
    sidebar = Sidebar(workspaces, window_id, transient_errors=_KITTY_UNREACHED)
    try:
        with closing(nudges), open_terminal(os.ctermid()) as terminal:
            run(sidebar, terminal, nudges, Debouncer(NUDGE_QUIET_S, NUDGE_MAX_WAIT_S, time.monotonic))
    except Exception:  # anything: the dock closes with the Sidebar, so the log is the only place left to say why
        _report(traceback.format_exc().rstrip())
        return 1
    return 0


def log_path() -> Path:
    """Where the Sidebar says why it stopped: <cache>/kitty-workspaces/sidebar.log."""
    cache_home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache_home / "kitty-workspaces" / "sidebar.log"


def _report(message: str) -> None:
    print(f"{_PROG}: {message}", file=sys.stderr)
    log = log_path()
    with suppress(OSError):  # an unwritable log leaves the stderr copy only
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a") as log_file:
            log_file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {_PROG}: {message}\n")

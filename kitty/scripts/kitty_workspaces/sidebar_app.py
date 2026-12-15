"""The Sidebar's event loop and composition root (scripts/sidebar.py); what it does lives in kitty_workspaces.sidebar.

Runs as the program of the Sidebar dock (sidebar_dock) and talks to its own
kitty over remote control ($KITTY_LISTEN_ON). It never polls: the Sidebar
reads the Workspaces at start-up, then kitty's watcher pushes it their rows
after each burst of changes (nudge, row_codec), which it only redraws. Once
it listens for pushes it says so through a user var on its window
(nudge.LISTENING_VAR), and kitty pushes it the rows, Repo statuses included,
which its own read cannot give. It says so again after each retry read
that got through, since that read's rows replaced the pushed ones, and
kitty pushes nothing it pushed last unless told. A message it cannot read
(another version, rows that did not fit) makes it read kitty instead, and
says nothing: kitty would push the same message again. When kitty cannot be
asked, it reads again every READ_RETRY_S until kitty answers or pushes.
Input and resizes only redraw it.
Each of its reads lists kitty's Workspace recipes directory, found from the
environment kitty gave it (recipe_files), to mark the Ad-hoc Workspaces.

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
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Protocol

from kitty_remote.client import KittyRemoteControl, RemoteControlError

from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.nudge import LISTENING_VAR, RowReceiver
from kitty_workspaces.recipe_files import recipe_names, sidebar_recipes_dir
from kitty_workspaces.row_codec import RowMessageError, decode_rows
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_view import SidebarView
from kitty_workspaces.terminal import open_terminal
from kitty_workspaces.terminal_input import InputDecoder
from kitty_workspaces.transports import SocketTransport

READ_RETRY_S: Final = 0.5
"""How long after kitty could not be asked the Sidebar reads it again."""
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
    def set_user_var(self, name: str, value: str) -> None: ...


@dataclass(slots=True)
class ReadRetry:
    """When the Sidebar reads kitty again after kitty could not be asked: `after_s` after it first failed."""

    after_s: float
    clock: Callable[[], float]
    _due: float | None = field(default=None, init=False)

    def update(self, failed: bool) -> None:
        """Start the wait when kitty just failed; drop it once a read or a push got through."""
        if not failed:
            self._due = None
        elif self._due is None:
            self._due = self.clock() + self.after_s

    def wait_s(self) -> float | None:
        """Seconds until the next read is due (a poll timeout); None when none is."""
        return None if self._due is None else max(0.0, self._due - self.clock())

    def due(self) -> bool:
        """True once per wait, as soon as it is over: time to read."""
        if self._due is None or self.clock() < self._due:
            return False
        self._due = None
        return True


def run(sidebar: Sidebar, screen: Screen, pushes: RowReceiver, retry: ReadRetry) -> None:
    """Show the Sidebar until its tty closes, redrawing after every event."""
    decoder = InputDecoder()
    screen.set_user_var(LISTENING_VAR, "1")  # kitty pushes the rows again: any push before now was lost
    sidebar.start()
    _show(sidebar, screen)
    while True:
        retry.update(sidebar.failed)
        readable, _, _ = select.select([screen.input_fd, screen.resize_fd, pushes], [], [], retry.wait_s())
        if screen.input_fd in readable:
            data = screen.read()
            if not data:
                return
            for event in decoder.feed(data):
                sidebar.handle(event)
        if screen.resize_fd in readable:
            screen.drain_resizes()
        if pushes in readable:
            _take_push(sidebar, pushes.drain())
        if retry.due():
            sidebar.refresh()
            if not sidebar.failed:  # its rows replaced the pushed ones, Repo statuses and all: have kitty push again
                screen.set_user_var(LISTENING_VAR, "1")
        _show(sidebar, screen)


def _take_push(sidebar: Sidebar, message: bytes | None) -> None:
    """Show the pushed rows; a message the Sidebar cannot read makes it read kitty instead."""
    if message is None:
        return
    try:
        rows = decode_rows(message)
    except RowMessageError:
        sidebar.refresh()
        return
    sidebar.pushed(rows)


def _show(sidebar: Sidebar, screen: Screen) -> None:
    size = screen.size()
    screen.show(sidebar.view(size.columns, size.lines))


def listen_for_pushes(uid: int, kitty_pid: int, wait_s: float = LISTEN_WAIT_S) -> RowReceiver:
    """The nudge channel of kitty `kitty_pid`, waiting up to `wait_s` for a closing Sidebar to let go of it.

    OSError when another Sidebar still listens after that.
    """
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return RowReceiver(uid, kitty_pid)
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
        pushes = listen_for_pushes(os.getuid(), kitty_pid)
    except OSError as error:
        _report(f"kitty {kitty_pid} already has a Sidebar ({error})")
        return 1
    workspaces = KittyWorkspaces(SocketTransport(address, KittyRemoteControl()))
    recipes_dir = sidebar_recipes_dir(os.environ)
    sidebar = Sidebar(
        workspaces, window_id, transient_errors=_KITTY_UNREACHED, recipe_names=lambda: recipe_names(recipes_dir)
    )
    try:
        with closing(pushes), open_terminal(os.ctermid()) as terminal:
            run(sidebar, terminal, pushes, ReadRetry(READ_RETRY_S, time.monotonic))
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

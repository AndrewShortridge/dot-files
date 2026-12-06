"""The Sidebar app: the event loop feeding input, resizes and nudges to the Sidebar, the nudge channel, failures."""

from __future__ import annotations

import io
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from dataclasses import dataclass, field
from pathlib import Path
from unittest import mock

from kitty_workspaces.domain import OSWindowSnapshot
from kitty_workspaces.fakes import FakeClock, FakeWorkspaces, snapshot, unused_kitty_pid
from kitty_workspaces.nudge import Debouncer, NudgeReceiver, send_nudge
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_app import listen_for_nudges, log_path, main, run
from kitty_workspaces.sidebar_view import SidebarView

SIDEBAR_ID = 9
UID = os.getuid()
WIDTH, HEIGHT = 24, 10


@dataclass
class CountingWorkspaces(FakeWorkspaces):
    reads: int = 0

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        self.reads += 1
        return super().os_window(window_id)


def kitty() -> CountingWorkspaces:
    return CountingWorkspaces({SIDEBAR_ID: snapshot("alpha", "beta", "gamma", active="alpha", sidebar=SIDEBAR_ID)})


@dataclass
class PipeScreen:
    """A Screen whose input and resize signal are pipes, preloaded before the loop runs."""

    input_fd: int
    resize_fd: int
    views: list[SidebarView] = field(default_factory=list[SidebarView])

    def read(self) -> bytes:
        return os.read(self.input_fd, 4096)

    def drain_resizes(self) -> None:
        os.read(self.resize_fd, 64)

    def size(self) -> os.terminal_size:
        return os.terminal_size((WIDTH, HEIGHT))

    def show(self, view: SidebarView) -> None:
        self.views.append(view)


class RunTest(unittest.TestCase):
    """The loop runs until its input ends; with a zero quiet time a nudge burst is over as soon as it is read.

    The input ends on the loop's second read when something was typed, so an ignored key ("x") lets the loop
    handle a preloaded resize or nudge burst before it stops.
    """

    def run_sidebar(
        self, workspaces: FakeWorkspaces, *, typed: bytes = b"", resized: bool = False, nudges: int = 0
    ) -> PipeScreen:
        kitty_pid = unused_kitty_pid()
        receiver = NudgeReceiver(UID, kitty_pid)
        self.addCleanup(receiver.close)
        input_read, input_write = os.pipe()
        resize_read, resize_write = os.pipe()
        for fd in (input_read, resize_read, resize_write):
            self.addCleanup(os.close, fd)
        os.write(input_write, typed)
        os.close(input_write)
        if resized:
            os.write(resize_write, b"\x1c")
        for _ in range(nudges):
            send_nudge(UID, kitty_pid)
        screen = PipeScreen(input_read, resize_read)
        sidebar = Sidebar(workspaces, SIDEBAR_ID, transient_errors=())
        run(sidebar, screen, receiver, Debouncer(0.0, 0.0, FakeClock()))
        return screen

    def test_reads_kitty_and_draws_on_startup(self) -> None:
        workspaces = kitty()
        screen = self.run_sidebar(workspaces)
        self.assertEqual(workspaces.reads, 1)
        self.assertEqual([row.name for row in screen.views[0].line_rows if row], ["alpha", "beta", "gamma"])

    def test_a_click_switches_through_the_decoded_input(self) -> None:
        workspaces = kitty()
        self.run_sidebar(workspaces, typed=b"\x1b[<0;5;3M\x1b[<0;5;3m")
        self.assertEqual(workspaces.calls, [("switch_to", "beta")])

    def test_keys_after_focus_switch_and_release_once(self) -> None:
        workspaces = kitty()
        self.run_sidebar(workspaces, typed=b"\x1b[Ijj\r\x1b[O")
        self.assertEqual(workspaces.calls, [("release_sidebar_focus",), ("switch_to", "gamma")])

    def test_a_burst_of_nudges_rereads_kitty_once(self) -> None:
        workspaces = kitty()
        self.run_sidebar(workspaces, typed=b"x", nudges=3)
        self.assertEqual(workspaces.reads, 2)

    def test_a_resize_redraws_without_rereading_kitty(self) -> None:
        workspaces = kitty()
        screen = self.run_sidebar(workspaces, typed=b"x", resized=True)
        self.assertEqual(workspaces.reads, 1)
        self.assertGreaterEqual(len(screen.views), 2)


class ListenForNudgesTest(unittest.TestCase):
    def test_waits_for_a_closing_sidebar_to_let_go(self) -> None:
        kitty_pid = unused_kitty_pid()
        closing = NudgeReceiver(UID, kitty_pid)
        timer = threading.Timer(0.05, closing.close)
        timer.start()
        self.addCleanup(timer.join)
        receiver = listen_for_nudges(UID, kitty_pid, wait_s=1.0)
        self.addCleanup(receiver.close)
        send_nudge(UID, kitty_pid)
        self.assertEqual(receiver.drain(), 1)

    def test_gives_up_while_another_sidebar_keeps_listening(self) -> None:
        kitty_pid = unused_kitty_pid()
        other = NudgeReceiver(UID, kitty_pid)
        self.addCleanup(other.close)
        with self.assertRaises(OSError):
            listen_for_nudges(UID, kitty_pid, wait_s=0.05)


class MainFailureTest(unittest.TestCase):
    """A Sidebar that cannot run says why in its log, as its dock closes with it, and exits 1."""

    def main_with(self, environment: dict[str, str]) -> tuple[int, str]:
        """Exit code and log of main() run with `environment` (a fresh cache dir added)."""
        cache = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, {**environment, "XDG_CACHE_HOME": cache}, clear=True))
        with redirect_stderr(io.StringIO()):
            code = main()
        log = log_path()
        self.assertEqual(log, Path(cache, "kitty-workspaces", "sidebar.log"))
        return code, log.read_text()

    def test_outside_a_kitty_dock(self) -> None:
        code, log = self.main_with({})
        self.assertEqual(code, 1)
        self.assertIn("$KITTY_LISTEN_ON is not set", log)

    def test_when_kitty_already_has_a_sidebar(self) -> None:
        kitty_pid = unused_kitty_pid()
        other = NudgeReceiver(UID, kitty_pid)
        self.addCleanup(other.close)
        code, log = self.main_with(
            {"KITTY_LISTEN_ON": "unix:@nobody", "KITTY_WINDOW_ID": str(SIDEBAR_ID), "KITTY_PID": str(kitty_pid)}
        )
        self.assertEqual(code, 1)
        self.assertIn(f"kitty {kitty_pid} already has a Sidebar", log)


if __name__ == "__main__":
    unittest.main()

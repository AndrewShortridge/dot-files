"""The Sidebar app: the event loop feeding input, resizes and pushed rows to the Sidebar, its reads, failures."""

from __future__ import annotations

import io
import os
import tempfile
import threading
import unittest
from contextlib import closing, redirect_stderr
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final
from unittest import mock

from kitty_workspaces.domain import OSWindowSnapshot, WorkspaceRow
from kitty_workspaces.fakes import FakeClock, FakeWorkspaces, snapshot, unused_kitty_pid
from kitty_workspaces.nudge import LISTENING_VAR, RowReceiver, send_rows
from kitty_workspaces.row_codec import VERSION, encode_rows
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_app import ReadRetry, listen_for_pushes, log_path, main, run
from kitty_workspaces.sidebar_view import LineStyle, SidebarView

SIDEBAR_ID = 9
UID = os.getuid()
WIDTH, HEIGHT = 24, 10


class Unreachable(Exception):
    """kitty could not be asked: the transient error of these tests."""


@dataclass
class CountingWorkspaces(FakeWorkspaces):
    """Counts the Sidebar's reads of kitty; the first `failing_reads` of them fail."""

    reads: int = 0
    failing_reads: int = 0

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        self.reads += 1
        if self.reads <= self.failing_reads:
            raise Unreachable("kitty timed out")
        return super().os_window(window_id)


def kitty() -> CountingWorkspaces:
    return CountingWorkspaces({SIDEBAR_ID: snapshot("alpha", "beta", "gamma", active="alpha", sidebar=SIDEBAR_ID)})


@dataclass
class PipeScreen:
    """A Screen whose input and resize signal are pipes, preloaded before the loop runs."""

    input_fd: int
    resize_fd: int
    views: list[SidebarView] = field(default_factory=list[SidebarView])
    user_vars: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])

    def read(self) -> bytes:
        return os.read(self.input_fd, 4096)

    def drain_resizes(self) -> None:
        os.read(self.resize_fd, 64)

    def size(self) -> os.terminal_size:
        return os.terminal_size((WIDTH, HEIGHT))

    def show(self, view: SidebarView) -> None:
        self.views.append(view)

    def set_user_var(self, name: str, value: str) -> None:
        self.user_vars.append((name, value))


LISTENING: Final = (LISTENING_VAR, "1")
"""The Sidebar telling kitty it listens for pushes."""


PUSHED: Final = (
    WorkspaceRow("alpha", 1, False, 1),
    WorkspaceRow("beta", 2, True, 3),
)


def names(screen: PipeScreen) -> list[str]:
    """The Workspace names of the last frame."""
    return [row.name for row in screen.views[-1].line_rows if row]


def error_shown(view: SidebarView) -> bool:
    return any(line.style is LineStyle.ERROR for line in view.lines)


class SidebarLoopCase(unittest.TestCase):
    """The loop runs until its input ends, on a clock that never moves, so a read due after an error is due at once.

    The input ends on the loop's second read when something was typed, so an ignored key ("x") lets the loop
    handle a preloaded resize or pushed message before it stops.
    """

    def run_loop(
        self,
        sidebar: Sidebar,
        *,
        typed: bytes = b"",
        resized: bool = False,
        pushed: tuple[bytes, ...] = (),
        retry_after_s: float = 0.0,
    ) -> PipeScreen:
        """The screen after `sidebar`'s loop ran over this input, resize and pushed messages."""
        kitty_pid = unused_kitty_pid()
        input_read, input_write = os.pipe()
        resize_read, resize_write = os.pipe()
        for fd in (input_read, resize_read, resize_write):
            self.addCleanup(os.close, fd)
        os.write(input_write, typed)
        os.close(input_write)
        if resized:
            os.write(resize_write, b"\x1c")
        screen = PipeScreen(input_read, resize_read)
        # Closed at once: the next run listens for the same kitty.
        with closing(RowReceiver(UID, kitty_pid)) as receiver:
            for message in pushed:
                send_rows(UID, kitty_pid, message)
            run(sidebar, screen, receiver, ReadRetry(retry_after_s, FakeClock()))
        return screen


class RunTest(SidebarLoopCase):
    def run_sidebar(
        self,
        workspaces: FakeWorkspaces,
        *,
        typed: bytes = b"",
        resized: bool = False,
        pushed: tuple[bytes, ...] = (),
        retry_after_s: float = 0.0,
    ) -> PipeScreen:
        recipes = frozenset(("alpha", "beta", "gamma"))  # none Ad-hoc: test_ad_hoc_marker covers those
        sidebar = Sidebar(workspaces, SIDEBAR_ID, transient_errors=(Unreachable,), recipe_names=lambda: recipes)
        return self.run_loop(sidebar, typed=typed, resized=resized, pushed=pushed, retry_after_s=retry_after_s)

    def test_reads_kitty_and_draws_on_startup(self) -> None:
        workspaces = kitty()
        screen = self.run_sidebar(workspaces)
        self.assertEqual(workspaces.reads, 1)
        self.assertEqual([row.name for row in screen.views[0].line_rows if row], ["alpha", "beta", "gamma"])
        self.assertEqual(screen.user_vars, [LISTENING], "kitty pushes the rows, Repo statuses included, once told")

    def test_a_click_switches_through_the_decoded_input(self) -> None:
        workspaces = kitty()
        self.run_sidebar(workspaces, typed=b"\x1b[<0;5;3M\x1b[<0;5;3m")
        self.assertEqual(workspaces.calls, [("switch_to", "beta")])

    def test_keys_after_focus_switch_and_release_once(self) -> None:
        workspaces = kitty()
        self.run_sidebar(workspaces, typed=b"\x1b[Ijj\r\x1b[O")
        self.assertEqual(workspaces.calls, [("release_sidebar_focus",), ("switch_to", "gamma")])

    def test_pushed_rows_redraw_without_reading_kitty(self) -> None:
        workspaces = kitty()
        screen = self.run_sidebar(workspaces, typed=b"x", pushed=(encode_rows(PUSHED),))
        self.assertEqual(workspaces.reads, 1)
        self.assertEqual(names(screen), ["alpha", "beta"])
        self.assertEqual(screen.views[-1].lines[2].text.rstrip()[:2], "▸2")

    def test_a_burst_of_pushes_shows_the_latest_without_reading_kitty(self) -> None:
        workspaces = kitty()
        burst = (encode_rows(PUSHED[:1]), encode_rows(()), encode_rows(PUSHED))
        screen = self.run_sidebar(workspaces, typed=b"x", pushed=burst)
        self.assertEqual(workspaces.reads, 1)
        self.assertEqual(names(screen), ["alpha", "beta"])

    def test_a_message_of_an_unknown_version_is_ignored_and_kitty_is_read(self) -> None:
        workspaces = kitty()
        unknown = bytes([VERSION + 1]) + encode_rows(PUSHED)[1:]
        screen = self.run_sidebar(workspaces, typed=b"x", pushed=(unknown,))
        self.assertEqual(workspaces.reads, 2)
        self.assertEqual(names(screen), ["alpha", "beta", "gamma"])
        self.assertEqual(screen.user_vars, [LISTENING], "kitty would push the same message again")

    def test_rows_that_did_not_fit_are_read_from_kitty(self) -> None:
        workspaces = kitty()
        too_many = tuple(WorkspaceRow(f"w{n}", n, False, 1) for n in range(1, 100))
        screen = self.run_sidebar(workspaces, typed=b"x", pushed=(encode_rows(too_many),))
        self.assertEqual(workspaces.reads, 2)
        self.assertEqual(names(screen), ["alpha", "beta", "gamma"])
        self.assertEqual(screen.user_vars, [LISTENING], "kitty would push the same message again")

    def test_after_kitty_could_not_be_asked_kitty_is_read_again(self) -> None:
        workspaces = kitty()
        workspaces.failing_reads = 1
        screen = self.run_sidebar(workspaces, typed=b"x")
        self.assertTrue(error_shown(screen.views[0]))
        self.assertEqual(workspaces.reads, 2)
        self.assertEqual(names(screen), ["alpha", "beta", "gamma"])
        self.assertFalse(error_shown(screen.views[-1]))
        self.assertEqual(screen.user_vars, [LISTENING, LISTENING], "the read replaced the pushed rows: push them again")

    def test_a_push_after_kitty_could_not_be_asked_clears_the_error(self) -> None:
        workspaces = kitty()
        workspaces.failing_reads = 1
        screen = self.run_sidebar(workspaces, typed=b"x", pushed=(encode_rows(PUSHED),), retry_after_s=60.0)
        self.assertTrue(error_shown(screen.views[0]))
        self.assertEqual(workspaces.reads, 1)
        self.assertEqual(names(screen), ["alpha", "beta"])
        self.assertFalse(error_shown(screen.views[-1]))

    def test_a_resize_redraws_without_rereading_kitty(self) -> None:
        workspaces = kitty()
        screen = self.run_sidebar(workspaces, typed=b"x", resized=True)
        self.assertEqual(workspaces.reads, 1)
        self.assertGreaterEqual(len(screen.views), 2)


class ReadRetryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.retry = ReadRetry(0.5, self.clock)

    def test_nothing_failed_means_no_read_and_no_timeout(self) -> None:
        self.retry.update(failed=False)
        self.assertIsNone(self.retry.wait_s())
        self.assertFalse(self.retry.due())

    def test_a_read_is_due_once_the_wait_after_the_failure_is_over(self) -> None:
        self.retry.update(failed=True)
        self.clock.now = 0.2
        self.retry.update(failed=True)
        self.assertAlmostEqual(self.retry.wait_s() or 0.0, 0.3)
        self.assertFalse(self.retry.due())
        self.clock.now = 0.5
        self.assertTrue(self.retry.due())
        self.assertFalse(self.retry.due())

    def test_getting_through_drops_the_pending_read(self) -> None:
        self.retry.update(failed=True)
        self.retry.update(failed=False)
        self.clock.now = 1.0
        self.assertFalse(self.retry.due())


class ListenForPushesTest(unittest.TestCase):
    def test_waits_for_a_closing_sidebar_to_let_go(self) -> None:
        kitty_pid = unused_kitty_pid()
        closing = RowReceiver(UID, kitty_pid)
        timer = threading.Timer(0.05, closing.close)
        timer.start()
        self.addCleanup(timer.join)
        receiver = listen_for_pushes(UID, kitty_pid, wait_s=1.0)
        self.addCleanup(receiver.close)
        send_rows(UID, kitty_pid, b"rows")
        self.assertEqual(receiver.drain(), b"rows")

    def test_gives_up_while_another_sidebar_keeps_listening(self) -> None:
        kitty_pid = unused_kitty_pid()
        other = RowReceiver(UID, kitty_pid)
        self.addCleanup(other.close)
        with self.assertRaises(OSError):
            listen_for_pushes(UID, kitty_pid, wait_s=0.05)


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
        other = RowReceiver(UID, kitty_pid)
        self.addCleanup(other.close)
        code, log = self.main_with(
            {"KITTY_LISTEN_ON": "unix:@nobody", "KITTY_WINDOW_ID": str(SIDEBAR_ID), "KITTY_PID": str(kitty_pid)}
        )
        self.assertEqual(code, 1)
        self.assertIn(f"kitty {kitty_pid} already has a Sidebar", log)


if __name__ == "__main__":
    unittest.main()

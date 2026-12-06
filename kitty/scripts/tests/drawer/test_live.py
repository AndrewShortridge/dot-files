"""Live Drawer tests: real Drawers through the composed toggle.

Each test shows real Drawers (layer-shell panels that appear on screen for a
moment and take keyboard focus) in a private Drawer group `test-<pid>-...`, on
a private tmux server, so the user's Drawers and Drawer backend are never
touched. Cleanup closes the Drawer, removes its log and lock, and finally the
tmux server. Runs only with DRAWER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar, Final

from drawer_support import end_backend_session, remove_backend_server
from kitty_drawer.cli import Drawer, compose
from kitty_drawer.domain import DrawerGroup
from kitty_drawer.kitty_window import drawer_address, log_path
from kitty_drawer.naming import NAMESPACE
from kitty_drawer.toggle import Outcome
from kitty_remote.live_testing import RC, poll, skip_unless_live, type_text, wait_until

_TIMEOUT_S: Final = 8.0


def _parent_pid(pid: int) -> int:
    # /proc/<pid>/stat: "pid (comm) state ppid ..."; comm may contain spaces.
    stat = Path(f"/proc/{pid}/stat").read_text()
    return int(stat.rsplit(")", 1)[1].split()[1])


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _keyboard_focused_os_window(address: str) -> int | None:
    """The id of the kitty's OS window holding keyboard focus; None while none of its OS windows does."""
    return next((os_window["id"] for os_window in RC.ls(address) if os_window["is_focused"]), None)


@skip_unless_live("DRAWER_LIVE")
class LiveDrawerTest(unittest.TestCase):
    drawer: ClassVar[Drawer]
    group: DrawerGroup
    address: str
    scratch: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.drawer = compose(tmux_server=f"{NAMESPACE}-test-{os.getpid()}")
        cls.addClassCleanup(remove_backend_server, cls.drawer.backend)

    def setUp(self) -> None:
        self.group = DrawerGroup(f"test-{os.getpid()}-{self._testMethodName[-40:]}")
        self.address = drawer_address(self.drawer.window.uid, self.group)
        scratch = tempfile.TemporaryDirectory()
        self.scratch = Path(scratch.name)
        self.addCleanup(scratch.cleanup)
        self.addCleanup(log_path(self.drawer.window.cache_home, self.group).unlink, missing_ok=True)
        self.addCleanup(self.drawer.lock.lock_path(self.group).unlink, missing_ok=True)
        self.addCleanup(end_backend_session, self.drawer.backend, self.group)
        self.addCleanup(self._close_drawer)

    def _toggle(self, expected: Outcome) -> None:
        self.assertIs(self.drawer.toggle.toggle(self.group, os.getcwd()), expected)

    def _close_drawer(self) -> None:
        self.drawer.window.close(self.group)
        wait_until(lambda: not self.drawer.window.is_open(self.group), _TIMEOUT_S)

    def _drawer_kitty_pid(self) -> int:
        """The Drawer's kitty: parent of the program in its only window."""
        window = RC.ls(self.address)[0]["tabs"][0]["windows"][0]
        return _parent_pid(window["pid"])

    def _shell_pid(self) -> int:
        """Ask the shell in the Drawer for its pid (retyped until the shell is ready to read it)."""
        report = self.scratch / "shell.pid"
        report.unlink(missing_ok=True)
        # Leading space and no HISTFILE keep the probe out of the user's shell history.
        command = f" unset HISTFILE; echo $$ > {report}.new && mv {report}.new {report}\r"

        def reported_pid() -> int | None:
            type_text(self.address, command)
            return poll(lambda: int(report.read_text()) if report.exists() else None, timeout_s=1.0)

        pid = poll(reported_pid, _TIMEOUT_S)
        if pid is None:
            self.fail(f"the shell in Drawer {self.group.name} never reported its pid")
        return pid

    def _wait_until_closed(self, kitty_pid: int) -> None:
        if not wait_until(lambda: not _alive(kitty_pid), _TIMEOUT_S):
            self.fail(f"Drawer kitty {kitty_pid} still running after the Drawer closed")

    def test_hide_closes_the_drawer_and_show_reattaches_its_processes_in_a_new_drawer_kitty(
        self,
    ) -> None:
        self._toggle(Outcome.SHOWN)
        first_kitty = self._drawer_kitty_pid()
        shell = self._shell_pid()

        self._toggle(Outcome.HIDDEN)
        self._wait_until_closed(first_kitty)
        self.assertTrue(_alive(shell), "the Drawer's shell died when the Drawer was hidden")

        self._toggle(Outcome.SHOWN)
        self.assertNotEqual(self._drawer_kitty_pid(), first_kitty)
        self.assertEqual(self._shell_pid(), shell)

    def test_hiding_hands_keyboard_focus_back_to_the_previous_kitty_window_every_time(
        self,
    ) -> None:
        main_address = os.environ.get("KITTY_LISTEN_ON")
        main_window = os.environ.get("KITTY_WINDOW_ID")
        if not main_address or not main_window:
            self.skipTest("needs to run inside kitty with remote control ($KITTY_LISTEN_ON, $KITTY_WINDOW_ID)")
        RC.call(main_address, "focus-window", {"match": f"id:{main_window}"})
        previous = poll(lambda: _keyboard_focused_os_window(main_address), timeout_s=2.0)
        if previous is None:
            self.skipTest("the compositor did not focus this kitty window")

        for cycle in (1, 2):  # COSMIC used to trap the keyboard from the second hide on
            with self.subTest(cycle=cycle):
                self._toggle(Outcome.SHOWN)
                drawer_focused = poll(lambda: _keyboard_focused_os_window(self.address), timeout_s=2.0)
                self.assertIsNotNone(drawer_focused, "the shown Drawer did not take keyboard focus")
                self._toggle(Outcome.HIDDEN)
                refocused = wait_until(lambda: _keyboard_focused_os_window(main_address) == previous, 1.0)
                self.assertTrue(
                    refocused,
                    "keyboard focus did not return to the previous kitty window within 1s",
                )

    def test_drawer_creates_no_session_picker_socket(self) -> None:
        self._toggle(Outcome.SHOWN)
        drawer_kitty = self._drawer_kitty_pid()
        self.assertEqual(Path(f"/proc/{drawer_kitty}/comm").read_text().strip(), "kitty")
        self.assertFalse(
            Path(f"/tmp/kitty-{drawer_kitty}").exists(),
            "the Drawer's kitty created a /tmp/kitty-* socket; session tools would list it",
        )

    def test_exiting_the_shell_closes_the_drawer_and_the_next_show_is_fresh(self) -> None:
        self._toggle(Outcome.SHOWN)
        drawer_kitty = self._drawer_kitty_pid()
        shell = self._shell_pid()

        type_text(self.address, " exit\r")
        self._wait_until_closed(drawer_kitty)
        self.assertFalse(_alive(shell))

        self._toggle(Outcome.SHOWN)
        self.assertNotEqual(self._shell_pid(), shell)


if __name__ == "__main__":
    unittest.main()

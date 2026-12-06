"""Refresh watcher: kitty's tab bar and focus events nudge this kitty's Sidebar and never raise into kitty."""

from __future__ import annotations

import errno
import io
import os
import unittest
from contextlib import redirect_stderr
from unittest import mock

import kitty_workspaces_watcher as watcher
from kitty_workspaces.nudge import NudgeReceiver

# The watcher runs inside kitty; here the test process plays kitty.
KITTY_PID = os.getpid()


def failing_send(_uid: int, _kitty_pid: int) -> None:
    raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))


class RefreshWatcherTest(unittest.TestCase):
    def test_tab_bar_and_focus_events_nudge_this_kittys_sidebar(self) -> None:
        receiver = NudgeReceiver(os.getuid(), KITTY_PID)
        self.addCleanup(receiver.close)

        watcher.on_tab_bar_dirty(object(), object(), {"tab_manager": object()})
        watcher.on_focus_change(object(), object(), {"focused": True})

        self.assertEqual(receiver.drain(), 2)

    def test_a_failed_nudge_is_reported_not_raised(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(watcher, "send_nudge", failing_send), redirect_stderr(stderr):
            watcher.on_tab_bar_dirty(object(), object(), {"tab_manager": object()})
            watcher.on_focus_change(object(), object(), {"focused": True})

        self.assertIn("Too many open files", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

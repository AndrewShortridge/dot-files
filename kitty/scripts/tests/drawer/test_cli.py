"""The CLI: its group argument, and the exit status and log entry for each kind of failure."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitty_drawer.cli import main, parse_group
from kitty_drawer.domain import GLOBAL_GROUP, DrawerGroup
from kitty_drawer.flock_lock import FlockToggleLock
from kitty_drawer.kitty_window import log_path

UNSAFE_GROUPS = ("", "a b", "../x", "ws/1", "a:b", "naïve", "a" * 65)
# No Drawer listens for this group, so a toggle tries to show it.
GROUP = DrawerGroup(f"test-{os.getpid()}-cli")


class GroupArgumentTest(unittest.TestCase):
    def test_defaults_to_the_global_group(self) -> None:
        self.assertEqual(parse_group([]), GLOBAL_GROUP)
        self.assertEqual(parse_group(["toggle"]), GLOBAL_GROUP)

    def test_parses_a_named_group(self) -> None:
        self.assertEqual(parse_group(["toggle", "--group", "ws.1"]), DrawerGroup("ws.1"))

    def test_an_unsafe_group_is_a_usage_error(self) -> None:
        for name in UNSAFE_GROUPS:
            with (
                self.subTest(name=name),
                self.assertRaises(SystemExit) as raised,
                contextlib.redirect_stderr(io.StringIO()) as stderr,
            ):
                parse_group(["--group", name])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("invalid Drawer group", stderr.getvalue())


class ExitStatusTest(unittest.TestCase):
    """main() in a scratch home whose PATH holds only fake kitten and tmux executables."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.runtime = self.home / "runtime"
        self.runtime.mkdir()
        self.environ = {
            "HOME": str(self.home),
            "PATH": str(self.bin),
            "XDG_CACHE_HOME": str(self.home / "cache"),
            "XDG_RUNTIME_DIR": str(self.runtime),
        }

    def install(self, name: str, exit_status: int = 0) -> None:
        executable = self.bin / name
        executable.write_text(f"#!/bin/sh\necho '{name} says {exit_status}' >&2\nexit {exit_status}\n")
        executable.chmod(0o755)

    def run_main(self) -> tuple[int, str]:
        """Exit status and the group's log after one toggle."""
        with (
            mock.patch.dict(os.environ, self.environ),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            status = main(["toggle", "--group", GROUP.name])
        log = log_path(self.home / "cache", GROUP)
        return status, log.read_text() if log.exists() else ""

    def test_a_missing_executable_is_127_and_logged(self) -> None:
        self.install("kitten")
        status, log = self.run_main()
        self.assertEqual(status, 127)
        self.assertIn("drawer.py: tmux not found", log)

    def test_executables_in_local_bin_are_found_without_path(self) -> None:
        self.bin = self.home / ".local" / "bin"
        self.bin.mkdir(parents=True)
        self.install("kitten", exit_status=1)
        self.install("tmux")
        self.environ["PATH"] = ""
        status, log = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("kitten says 1", log)

    def test_a_failing_kitten_is_1_and_logged_after_its_own_output(self) -> None:
        self.install("kitten", exit_status=1)
        self.install("tmux")
        status, log = self.run_main()
        self.assertEqual(status, 1)
        kitten_output, report = log.splitlines()
        self.assertEqual(kitten_output, "kitten says 1")
        self.assertIn("drawer.py: the Drawer failed to start, see", report)

    def test_any_other_os_error_is_1_and_logged(self) -> None:
        self.install("kitten")
        self.install("tmux")
        self.runtime.rmdir()
        status, log = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("No such file or directory", log)

    def test_a_press_while_another_toggle_runs_is_0_and_not_logged(self) -> None:
        self.install("kitten", exit_status=1)
        self.install("tmux")
        with FlockToggleLock(self.runtime, os.getuid()).try_acquire(GROUP) as acquired:
            self.assertTrue(acquired)
            self.assertEqual(self.run_main(), (0, ""))


if __name__ == "__main__":
    unittest.main()

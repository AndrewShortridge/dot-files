"""Live Resumable program tests: a private kitty killed and started again brings back its Resumable programs.

Each test runs its own private kitty (live_support), whose windows run
`/bin/sh` without shell integration, so the snapshot pass reads their
programs from /proc; one window reports its command as kitty's shell
integration does (OSC 133), so the reported command line is used instead.
nvim runs on private config and data dirs, so it loads none of the user's
config. The coding agent is a stand-in script named `claude`, run through its
`python3` shebang the way a real agent CLI runs through `node` or `bun`.
Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os
import shlex
import tempfile
from pathlib import Path
from typing import Final
from unittest import mock

from kitty_remote.live_testing import type_text, wait_until
from kitty_remote.tree import Window
from kitty_workspaces.snapshot_files import SNAPSHOT_SUFFIX
from live_support import LiveWorkspaceTestCase, WorkspaceKitty, tab_sessions
from test_live_snapshots import foreground_commands, kill_hard, snapshots_dir, started_again, window_cwd

RESUMING: Final = "resuming"
"""An Ad-hoc Workspace whose windows run programs."""
_RESTORE_TIMEOUT_S: Final = 10.0
_FAKE_AGENT: Final = "#!/usr/bin/env python3\nimport time\ntime.sleep(600)\n"


def resuming_windows(kitty: WorkspaceKitty) -> list[Window]:
    """The windows of RESUMING in `kitty`."""
    return [
        window
        for os_window in kitty.ls()
        for tab in os_window["tabs"]
        if tab_sessions(tab) == {RESUMING}
        for window in tab["windows"]
    ]


class ResumableProgramsTest(LiveWorkspaceTestCase):
    def setUp(self) -> None:
        private = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="kitty-live-nvim-")))
        self.enterContext(
            mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(private / "config"), "XDG_DATA_HOME": str(private)})
        )
        super().setUp()

    def run_in_new_window(self, command: str, runs: list[str]) -> None:
        """Type `command` into a new window of the active tab, and wait until its foreground process runs `runs`."""
        before = self.kitty.window_ids()
        self.kitty.action("launch", "--cwd=current")
        window = self.kitty.opened_since(before)
        self.assertIsNotNone(window, "no window opened")
        type_text(self.kitty.address, command + "\r")
        started = wait_until(
            lambda: any(runs in foreground_commands(w) for w in resuming_windows(self.kitty) if w["id"] == window)
        )
        self.assertTrue(started, f"{command!r} never ran {runs}")

    def launched(self) -> set[tuple[str, ...]]:
        """The programs RESUMING's snapshot starts again."""
        path = snapshots_dir(self.kitty) / f"{RESUMING}{SNAPSHOT_SUFFIX}"
        if not path.exists():
            return set()
        launches = (shlex.split(line) for line in path.read_text().splitlines() if line.startswith("launch"))
        return {tuple(words[words.index("--") + 1 :]) for words in launches if "--" in words}

    def test_a_killed_kitty_starts_its_resumable_programs_again_and_every_other_window_is_a_shell(self) -> None:
        here = self.kitty.config_dir
        agent = here / "bin" / "claude"
        agent.parent.mkdir()
        agent.write_text(_FAKE_AGENT)
        agent.chmod(0o755)
        self.kitty.workspaces.create(RESUMING, str(here))
        type_text(self.kitty.address, "nvim kitty.conf\r")
        self.assertTrue(
            wait_until(
                lambda: any(["nvim", "kitty.conf"] in foreground_commands(w) for w in resuming_windows(self.kitty))
            )
        )
        self.run_in_new_window("sleep 600", ["sleep", "600"])
        self.run_in_new_window(str(agent), ["python3", str(agent)])
        self.run_in_new_window(f"{agent} --print hi", ["python3", str(agent), "--print", "hi"])
        # What kitty's bash integration reports at a prompt and when a command starts (OSC 133 A, then C with the
        # command line `%q`-quoted): `less kitty.conf`, though the window runs `sleep`; the snapshot takes the report.
        report = r"printf '\033]133;A\007\033]133;C;cmdline=less\\ kitty.conf\007'"
        self.run_in_new_window(f"{report}; exec sleep 601", ["sleep", "601"])
        # Starting a program in a window without shell integration changes no tab: a layout change rebuilds the
        # Workspace, reading every window's program.
        self.kitty.action("goto_layout", "grid")
        expected = {
            ("nvim", "kitty.conf"),
            ("python3", str(agent), "--continue"),
            ("python3", str(agent), "--print", "hi"),
            ("less", "kitty.conf"),
        }
        self.assertTrue(wait_until(lambda: self.launched() == expected), f"the snapshot holds {self.launched()}")

        kill_hard(self.kitty)
        with started_again(self.kitty) as again:

            def running() -> set[tuple[str, ...]]:
                return {tuple(command) for window in resuming_windows(again) for command in foreground_commands(window)}

            self.assertTrue(
                wait_until(lambda: len(resuming_windows(again)) == 5, _RESTORE_TIMEOUT_S), "RESUMING did not come back"
            )
            self.assertTrue(wait_until(lambda: expected <= running(), _RESTORE_TIMEOUT_S), f"running {running()}")
            restored = resuming_windows(again)
            with self.subTest("the window that ran sleep is a shell in its directory"):
                (shell,) = (w for w in restored if not {tuple(c) for c in foreground_commands(w)} & expected)
                self.assertEqual(window_cwd(shell), str(here))
                self.assertNotIn(["sleep", "600"], foreground_commands(shell))
            with self.subTest("every program runs in its directory"):
                self.assertEqual({window_cwd(window) for window in restored}, {str(here)})
            with self.subTest("the restored programs are kept in the next snapshot"):
                self.assertTrue(
                    wait_until(lambda: self.launched() == expected), f"the snapshot holds {self.launched()}"
                )
            self.assertLogClean(again)

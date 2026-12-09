"""The nvim save hook (scripts/repo-status-nvim-hook.lua): what nvim with it loaded writes to its terminal.

Inside kitty, nvim's terminal UI sets the user var the watcher reads to the
saved file's directory and clears it, once per save; outside kitty, and in
nvim with no terminal UI, it writes nothing. nvim runs on a pseudo-terminal
of the test's own, never in a kitty. Skipped without nvim on PATH.
"""

from __future__ import annotations

import base64
import json
import os
import pty
import re
import select
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from typing import Final

from kitty_workspaces.workspace_repos import REPO_TOUCHED_VAR
from repo_fixtures import stop_session, temp_dir

HOOK: Final = Path(__file__).resolve().parents[2] / "repo-status-nvim-hook.lua"
_TIMEOUT_S: Final = 10.0
_SET_USER_VAR: Final = re.compile(rb"\x1b\]1337;SetUserVar=([^=\x07]*)(=[^\x07]*)?\x07")
"""OSC 1337 SetUserVar, as kitty reads it: a key, then `=` and a base64 value, or nothing to clear the var."""
_OSC_1337: Final = b"\x1b]1337"


def _without_kitty(window_id: str | None) -> dict[str, str]:
    """The test's environment with nothing of the kitty it may run in; `KITTY_WINDOW_ID` set to `window_id` if any."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("KITTY_")}
    env["TERM"] = "xterm-256color"
    if window_id is not None:
        env["KITTY_WINDOW_ID"] = window_id
    return env


def user_vars(output: bytes) -> list[tuple[str, str | None]]:
    """Each user var `output` sets, in order: its key and decoded value, None for a var cleared."""
    return [
        (key.decode(), base64.b64decode(value.removeprefix(b"="), validate=True).decode() if value else None)
        for key, value in _SET_USER_VAR.findall(output)
    ]


def hooked_nvim(program: str, *lua_files: Path) -> list[str]:
    """nvim `program` with no user config, swap file or shada, the hook loaded, then each of `lua_files` in order."""
    loads = (arg for lua in (HOOK, *lua_files) for arg in ("--cmd", f"lua dofile({json.dumps(str(lua))})"))
    return [program, "--clean", "-n", "-i", "NONE", *loads]


class NvimSaveHookTest(unittest.TestCase):
    def setUp(self) -> None:
        nvim = shutil.which("nvim")
        if nvim is None:
            self.skipTest("no nvim on PATH")
        self.nvim = nvim
        self.directory = temp_dir(self)
        self.file = self.directory / "saved.txt"

    def terminal_ui(self, commands: list[str], *, window_id: str | None) -> bytes:
        """What nvim's terminal UI writes to its terminal running the ex `commands` once the UI attached, then quitting.

        Run on a pseudo-terminal, editing `self.file`, inside kitty window `window_id`, or outside kitty for None.
        """
        steps = json.dumps([*commands, "qall!"])
        on_attach = f"autocmd UIEnter * ++once call timer_start(0, {{-> execute({steps})}})"
        master, slave = pty.openpty()
        process = subprocess.Popen(
            [*hooked_nvim(self.nvim), "--cmd", on_attach, str(self.file)],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=self.directory,
            env=_without_kitty(window_id),
            start_new_session=True,
        )
        os.close(slave)
        self.addCleanup(os.close, master)
        self.addCleanup(stop_session, process)
        output = bytearray()
        deadline = time.monotonic() + _TIMEOUT_S
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.05)
            if not ready:
                continue
            try:
                chunk = os.read(master, 65536)
            except OSError:  # EIO: every process holding the terminal closed it
                break
            if not chunk:
                break
            output += chunk
        else:
            self.fail(f"nvim did not quit within {_TIMEOUT_S} s")
        self.assertEqual(process.wait(_TIMEOUT_S), 0)
        return bytes(output)

    def without_terminal_ui(self, *args: str) -> bytes:
        """What nvim run with `args` inside kitty window 1, saving `self.file`, writes on stdout and stderr.

        Its stdin stays open until it quits: `--embed` nvim quits at once when its RPC channel ends.
        """
        save = ["-c", f"call setline(1, 'x') | write! {self.file}", "-c", "qall!"]
        process = subprocess.Popen(
            [*hooked_nvim(self.nvim), *args, *save],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=self.directory,
            env=_without_kitty("1"),
        )
        self.addCleanup(stop_session, process)
        self.assertEqual(process.wait(_TIMEOUT_S), 0)
        stdout, stderr = process.communicate()
        return stdout + stderr

    def test_a_save_inside_kitty_sets_the_files_directory_then_clears_it(self) -> None:
        output = self.terminal_ui(["call setline(1, 'x')", "write"], window_id="1")
        self.assertEqual(user_vars(output), [(REPO_TOUCHED_VAR, str(self.directory)), (REPO_TOUCHED_VAR, None)])

    def test_each_save_is_an_event_even_in_the_same_directory(self) -> None:
        output = self.terminal_ui(["call setline(1, 'x')", "write", "write"], window_id="1")
        pair = [(REPO_TOUCHED_VAR, str(self.directory)), (REPO_TOUCHED_VAR, None)]
        self.assertEqual(user_vars(output), pair * 2)

    def test_a_git_command_fugitive_ran_names_its_git_directory(self) -> None:
        git_dir = "/repo/.git/worktrees/side"
        commands = [f"let g:fugitive_event = {json.dumps(git_dir)}", "doautocmd User FugitiveChanged"]
        output = self.terminal_ui(commands, window_id="1")
        self.assertEqual(user_vars(output), [(REPO_TOUCHED_VAR, git_dir), (REPO_TOUCHED_VAR, None)])

    def test_a_save_outside_kitty_sets_nothing(self) -> None:
        output = self.terminal_ui(["call setline(1, 'x')", "write"], window_id=None)
        self.assertTrue(self.file.exists(), "nvim did not save")
        self.assertNotIn(_OSC_1337, output)

    def test_nvim_without_a_terminal_ui_writes_nothing_on_a_save(self) -> None:
        for args in (["--headless"], ["-es"], ["--embed", "--headless"]):
            with self.subTest(" ".join(args)):
                self.file.unlink(missing_ok=True)
                output = self.without_terminal_ui(*args)
                self.assertTrue(self.file.exists(), "nvim did not save")
                # Headless nvim prints its own "written" message on stderr: only the escape sequence must not show.
                self.assertNotIn(_OSC_1337, output)


if __name__ == "__main__":
    unittest.main()

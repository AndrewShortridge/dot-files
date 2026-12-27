"""Live load-mode test: the kitten, the launcher, kitty's own Session parser and tabs, and the installed kitty-picker in
a private kitty (scripts/tests/workspaces/live_support.py).

The private kitty's one OS window gets three tabs; the picker, opened in load
mode over the second, finds a fixture Session by name and Enter loads it: the
second tab stays, the Session's two tabs come in with their layouts, window
counts and directory, and the first and third close. A Session kitty cannot
parse shows its cause in kitty's error window and leaves the three tabs. The
private kitty runs under an empty temporary home holding only the fixture
Sessions and a link to the installed kitty-picker. Needs the binary installed
(`cargo install --path crates/kitty_picker --root ~/.local`) and runs only with
PICKER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os
import time
from typing import Final

from kitty_remote.live_testing import LiveKittyTestCase, skip_unless_live, wait_until, window_cwd
from kitty_remote.tree import Tab
from live_support import WorkspaceKitty, private_kitty
from picker_live import enter_shows_error, ls_field, open_on, private_session_home
from pickers.frecency import load

LOAD_S: Final = 5.0
"""How long kitty may take to open the Session's windows and close the other tabs."""
SLEEPER: Final = "launch sh -c 'exec sleep 600'"
"""A window whose program lives through the test."""


@skip_unless_live("PICKER_LIVE")
class LiveSessionLoadTest(LiveKittyTestCase):
    kitty: WorkspaceKitty

    def setUp(self) -> None:
        home = private_session_home(self)
        self.sessions = home / ".config" / "kitty" / "sessions"
        self.sessions.mkdir(parents=True)
        self.workdir = home / "work"
        self.workdir.mkdir()
        self.kitty = self.enterContext(private_kitty())
        for _ in range(2):
            count = len(self.tabs())
            self.kitty.action("new_tab")
            self.assertTrue(wait_until(lambda count=count: len(self.tabs()) == count + 1), self.kitty.ls())
        self.first, self.second, self.third = (tab["id"] for tab in self.tabs())
        (window,) = (tab["windows"][0]["id"] for tab in self.tabs() if tab["id"] == self.second)
        self.kitty.focus_window(window)
        self.kitty.focus_os_window()
        self.name = f"live-load-{os.getpid()}-{time.monotonic_ns()}"

    def tabs(self) -> list[Tab]:
        """The tabs of the private kitty's one OS window."""
        (os_window,) = self.kitty.ls()
        return os_window["tabs"]

    def pick(self, text: str) -> int:
        """Write `text` as the Session self.name, and pick it in the load-mode picker over the second tab; the
        picker's window, once it shows the Session's row selected."""
        (self.sessions / f"{self.name}.conf").write_text(text, encoding="utf-8")
        return open_on(self, self.kitty, "load-session", self.name)

    def test_enter_on_a_session_keeps_the_pickers_tab_adds_the_sessions_tabs_and_closes_the_rest(self) -> None:
        picker = self.pick(
            f"new_tab edit\nlayout tall\ncd {self.workdir}\n{SLEEPER}\n{SLEEPER}\n"
            f"new_tab run\nlayout stack\n{SLEEPER}\nfocus_tab 0\n"
        )
        self.kitty.press("enter", picker)

        def loaded() -> bool:
            return [tab["id"] for tab in self.tabs()][:1] == [self.second] and len(self.tabs()) == 3

        self.assertTrue(wait_until(loaded, LOAD_S), f"{self.kitty.ls()}\nkitty's log:\n{self.kitty.log.read_text()}")
        _, edit, run = self.tabs()
        self.assertEqual(
            [(ls_field(tab, "title"), ls_field(tab, "layout"), len(tab["windows"])) for tab in (edit, run)],
            [("edit", "tall", 2), ("run", "stack", 1)],
        )
        self.assertEqual({window_cwd(window) for window in edit["windows"]}, {str(self.workdir)})
        self.assertEqual([tab["is_active"] for tab in (edit, run)], [True, False], "focus_tab 0, as kitty focuses it")
        usage = self.kitty.config_dir / "cache" / "picker-usage" / "sessions.json"
        self.assertIn(self.name, load(usage), "recorded where `s` ranks it too")
        self.assertLogClean(self.kitty)

    def test_a_session_kitty_cannot_parse_shows_why_and_leaves_the_tabs(self) -> None:
        picker = self.pick("new_tab edit\nbogus_directive\n")
        enter_shows_error(self, self.kitty, picker, "Unknown command in session file")
        self.assertEqual([tab["id"] for tab in self.tabs()], [self.first, self.second, self.third])

"""Live Session picker tests: the kitten, the launcher, kitty's own OS windows and focus, and the installed
kitty-picker in a private kitty (scripts/tests/workspaces/live_support.py).

A second OS window opens as a project's, under a name no Session, ssh host or
folder has; the picker, opened over the first OS window, finds it by that name
and Enter focuses it, or `ctrl+d` twice closes it. A Session seeded under the
temporary home is deleted by `ctrl+d` twice (through the installed ksession),
and kept when another key comes between. The private kitty runs under an empty
temporary home, so it lists no Session, ssh host or project folder of the
user's; only the installed kitty-picker and ksession are linked in. The picker
closes on focus loss, so kitty's OS window gets compositor focus first. Needs
the binaries installed (`cargo install --path crates/kitty_picker --root
~/.local`, ksession's `make install`) and runs only with PICKER_LIVE=1 in a
Wayland session.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import LiveKittyTestCase, skip_unless_live, wait_until
from live_support import WorkspaceKitty, private_kitty
from picker_live import ls_field, open_on, private_session_home, shows
from pickers.launcher import BINARY
from pickers.sessions import PROJECT_CLASS

KSESSION: Final = Path.home() / ".local" / "bin" / "ksession"
"""The installed ksession, which deletes a Session."""
FOCUS_S = 5.0
"""How long the compositor may take to focus an OS window kitty asks it to."""


@skip_unless_live("PICKER_LIVE")
class LiveSessionPickerTest(LiveKittyTestCase):
    kitty: WorkspaceKitty

    def setUp(self) -> None:
        home = private_session_home(self, (BINARY, KSESSION))
        self.sessions = home / ".config" / "kitty" / "sessions"
        """The private kitty's Sessions dir, as the Session picker and ksession read it."""
        self.kitty = self.enterContext(private_kitty())
        self.kitty.focus_os_window()

    def focused_class(self) -> object:
        """The class of the OS window the compositor has focused; None when none is."""
        return next((ls_field(os_window, "wm_class") for os_window in self.kitty.ls() if os_window["is_focused"]), None)

    def open_project_os_window(self, project: str) -> None:
        """Open a second OS window as `project`'s, then give the first one (its active window) focus back."""
        first = self.kitty.active_window()
        assert first is not None
        first_class = self.focused_class()
        before = self.kitty.window_ids()
        self.kitty.action("launch", "--type=os-window", f"--os-window-class={PROJECT_CLASS}{project}")
        self.assertIsNotNone(self.kitty.opened_since(before), "the project's OS window never opened")
        self.kitty.focus_window(first)
        self.assertTrue(wait_until(lambda: self.focused_class() == first_class, FOCUS_S), self.kitty.ls())

    def ask_to_delete(self, picker: int, title: str) -> None:
        """Press `ctrl+d` in the picker; its footer asks to confirm deleting `title`."""
        self.kitty.press("ctrl+d", picker)
        asked = f"press ctrl+d again to delete {title}"
        self.assertTrue(wait_until(lambda: bool(shows(self.kitty, picker, asked))), self.kitty.screen_text(picker))

    def seed_session(self, name: str) -> tuple[Path, Path]:
        """A saved Session `name`: its file and its state directory, as ksession saves them."""
        conf, state = self.sessions / f"{name}.conf", self.sessions / f"{name}.gen-1.state"
        state.mkdir(parents=True)
        (state / "tab-1.json").write_text("{}")
        conf.write_text("new_tab\n")
        return conf, state

    def project_classes(self) -> list[object]:
        return [ls_field(os_window, "wm_class") for os_window in self.kitty.ls()]

    def test_enter_on_an_os_window_row_focuses_that_os_window(self) -> None:
        project = f"live-session-picker-{os.getpid()}-{time.monotonic_ns()}"
        self.open_project_os_window(project)

        picker = open_on(self, self.kitty, "sessions", project)
        self.kitty.press("enter", picker)

        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        focused = wait_until(lambda: self.focused_class() == f"{PROJECT_CLASS}{project}", FOCUS_S)
        self.assertTrue(focused, f"focused: {self.focused_class()}; kitty's log:\n{self.kitty.log.read_text()}")
        self.assertLogClean(self.kitty)

    def test_ctrl_d_twice_on_a_session_deletes_its_files_and_the_picker_stays_open(self) -> None:
        conf, state = self.seed_session("doomed")
        picker = open_on(self, self.kitty, "sessions", "doomed")
        self.ask_to_delete(picker, "doomed")
        self.kitty.press("ctrl+d", picker)

        self.assertTrue(wait_until(lambda: not conf.exists() and not state.exists()), list(self.sessions.iterdir()))
        self.assertTrue(wait_until(lambda: bool(shows(self.kitty, picker, "No matches"))), "the row stayed")
        self.assertIn(picker, self.kitty.window_ids(), "the picker closed")
        self.assertLogClean(self.kitty)

    def test_another_key_after_ctrl_d_deletes_nothing(self) -> None:
        conf, state = self.seed_session("kept")
        picker = open_on(self, self.kitty, "sessions", "kept")
        self.ask_to_delete(picker, "kept")
        self.kitty.press("up", picker)
        asked = "press ctrl+d again"
        self.assertTrue(wait_until(lambda: not shows(self.kitty, picker, asked)), "the request stayed")
        self.ask_to_delete(picker, "kept")  # asks again: the first request is gone

        self.assertTrue(conf.exists() and state.exists())
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertTrue(conf.exists() and state.exists())
        self.assertLogClean(self.kitty)

    def test_ctrl_d_twice_on_an_os_window_row_closes_that_os_window_not_the_target_windows(self) -> None:
        self.open_project_os_window("doomed")
        target = self.kitty.active_window()
        picker = open_on(self, self.kitty, "sessions", "doomed")
        self.ask_to_delete(picker, "doomed")
        self.kitty.press("ctrl+d", picker)

        closed = wait_until(lambda: f"{PROJECT_CLASS}doomed" not in self.project_classes(), FOCUS_S)
        self.assertTrue(closed, self.kitty.ls())
        self.assertIn(target, self.kitty.window_ids(), "the Target window closed")
        self.assertLogClean(self.kitty)

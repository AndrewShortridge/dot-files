"""Live-test support for the Picker live tests: opening a Picker in a private kitty and reading its screen, and a
private kitty set up for Workspaces (scripts/tests/workspaces/live_support.py) with some open."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final
from unittest import mock

from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import REPO, KittyInstance, LiveKittyTestCase, poll, type_text, wait_until
from kitty_remote.tree import windows
from live_support import ALPHA, BETA, GAMMA, WorkspaceKitty, private_kitty, tab_sessions
from pickers.launcher import BINARY, SOURCES

KITTEN: Final = REPO / "scripts" / "picker_kitten.py"
MARKER: Final = "▌"
"""The selected row's marker, left of its title."""


def screen_lines(kitty: KittyInstance, window_id: int) -> list[str] | None:
    """The lines on screen in window `window_id`; None while kitty cannot read them."""
    try:
        return kitty.screen_text(window_id).splitlines()
    except RemoteControlError:
        return None


def shows(kitty: KittyInstance, window_id: int, text: str) -> bool | None:
    """True when a line on screen in window `window_id` holds `text`; None otherwise, for `poll`."""
    lines = screen_lines(kitty, window_id)
    return True if lines is not None and any(text in line for line in lines) else None


def open_picker(case: unittest.TestCase, kitty: KittyInstance, source: str) -> int:
    """Open the Picker of the source named `source` over kitty's active window, as its key map runs the kitten; its
    window, once it shows its title."""
    return open_picker_asked(case, kitty, source)[0]


def open_picker_asked(case: unittest.TestCase, kitty: KittyInstance, source: str) -> tuple[int, int]:
    """open_picker, and when the open was asked for (CLOCK_MONOTONIC, ns): right before the kitten action's request."""
    title = SOURCES[source].title
    before = kitty.window_ids()
    asked = time.monotonic_ns()
    kitty.action("kitten", str(KITTEN), source)
    picker = kitty.opened_since(before)
    assert picker is not None, f"the {title} never opened; kitty's log:\n{kitty.log.read_text()}"
    case.assertIsNotNone(poll(lambda: shows(kitty, picker, title)), f"the {title} never drew")
    return picker, asked


def open_on(case: unittest.TestCase, kitty: KittyInstance, source: str, title: str) -> int:
    """open_picker, once typing `title` has selected the row of that title."""
    picker = open_picker(case, kitty, source)
    type_text(kitty.address, title)
    case.assertTrue(
        wait_until(lambda: bool(shows(kitty, picker, f"{MARKER} {title}"))),
        kitty.screen_text(picker),
    )
    return picker


def enter_shows_error(case: unittest.TestCase, kitty: KittyInstance, picker: int, message: str) -> None:
    """Enter in the Picker `picker` opens kitty's error window showing `message`."""
    before = kitty.window_ids()
    kitty.press("enter", picker)
    error = kitty.opened_since(before, timeout_s=5)
    assert error is not None, f"no error window opened; kitty's log:\n{kitty.log.read_text()}"
    case.assertTrue(wait_until(lambda: message in kitty.screen_text(error)))


def ls_field(item: Mapping[str, object], name: str) -> object:
    """`ls`'s field `name` of an OS window, tab or window; the tree's types leave out some `ls` sends."""
    return item.get(name)


def private_session_home(case: unittest.TestCase, binaries: Sequence[Path] = (BINARY,)) -> Path:
    """An empty temporary home, made the environment's HOME for the private kitty started next, holding links to
    `binaries` in its ~/.local/bin, with no project roots and that bin's ksession; skips `case` while one of
    `binaries` is not installed."""
    for binary in binaries:
        if not os.access(binary, os.X_OK):
            case.skipTest(f"{binary} is not installed")
    home = Path(case.enterContext(tempfile.TemporaryDirectory(prefix="picker-home-")))
    bin_dir = home / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    for binary in binaries:
        (bin_dir / binary.name).symlink_to(binary)
    # The private kitty drops every KITTY_ variable, KITTY_PROJECT_SESSIONS_DIR too, so its Sessions dir is
    # the one under HOME; KSESSION_ variables pass through and would name the user's roots and ksession.
    fake = {"HOME": str(home), "KSESSION_PROJECT_ROOTS": "", "KSESSION_IMPL": str(bin_dir / "ksession")}
    case.enterContext(mock.patch.dict(os.environ, fake))
    return home


SWITCH_S: Final = 5.0
"""How long a Workspace switch (a recipe opening its tabs included) may take to show."""


class OpenWorkspacesCase(LiveKittyTestCase):
    """A private kitty with a plain tab and the `recipes`, alpha and `beta proj` opened from theirs, `beta proj` last
    and active, its OS window focused; skipped while the binary is not installed."""

    kitty: WorkspaceKitty
    autostart_sidebar: bool = False
    recipes: tuple[str, ...] = (ALPHA, BETA, GAMMA)

    def setUp(self) -> None:
        if not os.access(BINARY, os.X_OK):
            self.skipTest(f"{BINARY} is not installed")
        self.kitty = self.enterContext(private_kitty(autostart_sidebar=self.autostart_sidebar))
        for name in self.recipes:
            self.kitty.add_recipe(name, 1)
        for name in (ALPHA, BETA):
            self.kitty.workspaces.switch_to(name)
            self.assertActive(name)
        self.kitty.focus_os_window()

    def active_workspace(self) -> str | None:
        snapshot = self.kitty.workspaces.os_window(None)
        return None if snapshot is None else snapshot.active_workspace

    def assertActive(self, name: str) -> None:
        active = wait_until(lambda: self.active_workspace() == name, SWITCH_S)
        self.assertTrue(active, f"the active Workspace is {self.active_workspace()}, not {name}")

    def window_of(self, workspace: str) -> int:
        """The one window of `workspace`'s one tab."""
        (window_id,) = (w["id"] for w in windows(self.kitty.ls()) if w["session_name"] == workspace)
        return window_id

    def tab_of(self, workspace: str) -> int:
        """The id of `workspace`'s one tab."""
        (tab_id,) = (
            tab["id"] for os_window in self.kitty.ls() for tab in os_window["tabs"] if workspace in tab_sessions(tab)
        )
        return tab_id

    def assertEnterShowsError(self, picker: int, message: str) -> None:
        """Enter in the Picker `picker` opens kitty's error window showing `message`, and leaves `beta proj` active."""
        enter_shows_error(self, self.kitty, picker, message)
        self.assertEqual(self.active_workspace(), BETA, "nothing else was focused")

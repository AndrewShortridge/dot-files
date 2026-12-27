"""Live-test support for the Picker live tests: opening a Picker in a private kitty and reading its screen, a private
kitty with its own $XDG_RUNTIME_DIR, traced or not, and its trace line, and a private kitty set up for Workspaces
(scripts/tests/workspaces/live_support.py) with some open."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import ClassVar, Final, Self, cast
from unittest import mock

from kitty_float.spawn import INSTALL_DIR_IN_HOME
from kitty_remote.live_testing import (
    REPO,
    KittyInstance,
    LiveKittyTestCase,
    poll,
    screen_text_lines,
    shows,
    type_text,
    wait_until,
)
from kitty_remote.tree import windows
from live_support import ALPHA, BETA, GAMMA, WorkspaceKitty, private_kitty, tab_sessions
from pickers.json_object import JsonObject, parse_json
from pickers.launcher import BINARY, SOURCES

KITTEN: Final = REPO / "scripts" / "picker_kitten.py"
MARKER: Final = "▌"
"""The selected row's marker, left of its title."""
WINDOW_ROW: Final = " › "
"""What every Window picker and Agent picker row's title holds, between its tab and its window title."""
RUNTIME_DIR: Final = "runtime"
"""A private kitty's $XDG_RUNTIME_DIR, in its config dir: its row files and trace log never land in yours."""
WARM_UP: Final = REPO / "scripts" / "picker_warmup_watcher.py"
MS: Final = 1_000
"""Microseconds in a millisecond: the trace line's unit."""


class PrivateRuntimeKitty(KittyInstance):
    """A private kitty (KittyInstance.private: its kitty.conf lines and all) with its own $XDG_RUNTIME_DIR."""

    ENV: ClassVar[tuple[str, ...]] = ()
    """More of kitty's own environment, as `name=value`."""

    @classmethod
    @contextmanager
    def running(cls, argv: Sequence[str], address: str, config_dir: Path, log_name: str) -> Generator[Self]:
        """KittyInstance.running, $XDG_RUNTIME_DIR in `config_dir` (RUNTIME_DIR, made once) and ENV set; Wayland's
        socket is still found in the caller's runtime dir, WAYLAND_DISPLAY made a path to it."""
        runtime_dir = config_dir / RUNTIME_DIR
        runtime_dir.mkdir(mode=0o700, exist_ok=True)
        wayland = Path(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
        env = ["env", f"XDG_RUNTIME_DIR={runtime_dir}", f"WAYLAND_DISPLAY={wayland}", *cls.ENV]
        with super().running([*env, *argv], address, config_dir, log_name) as instance:
            yield instance


class TracedKitty(PrivateRuntimeKitty):
    """A private kitty started with KITTY_PICKER_TRACE=1: kitty itself must have it (kitty.conf `env` reaches only
    its children), and KittyInstance.running drops the caller's KITTY_ variables."""

    ENV: ClassVar[tuple[str, ...]] = ("KITTY_PICKER_TRACE=1",)


def first_line(log: Path) -> JsonObject | None:
    """The first line of `log`, parsed; None until one is there whole."""
    try:
        with log.open("rb") as file:
            line = file.readline()
    except FileNotFoundError:
        return None
    if not line.endswith(b"\n"):
        return None
    value = parse_json(line.decode())
    assert isinstance(value, JsonObject), f"the trace line is {value!r}"
    return value


def trace_lines(log: Path) -> list[JsonObject]:
    """Every whole line of `log`, parsed; none while there is no log."""
    try:
        text = log.read_text()
    except FileNotFoundError:
        return []
    parsed = [parse_json(line) for line in text.splitlines(keepends=True) if line.endswith("\n")]
    lines = [line for line in parsed if isinstance(line, JsonObject)]
    assert len(lines) == len(parsed), f"the trace lines are {parsed!r}"
    return lines


def number(line: JsonObject, name: str) -> int:
    value = line[name]
    assert isinstance(value, int), f"{name} is {value!r}"
    return value


def numbers(line: JsonObject, name: str) -> list[int]:
    value = line[name]
    assert isinstance(value, list), f"{name} is {value!r}"
    items = cast("list[object]", value)
    whole = [item for item in items if isinstance(item, int)]
    assert len(whole) == len(items), f"{name} is {value!r}"
    return whole


def kitten_action_to_handler_us(line: JsonObject, asked: int) -> int:
    """From the kitten action's request, sent at `asked` (open_picker_asked), to the handler's start, in µs."""
    return (number(line, "start_ns") - asked) // 1_000


def key_press_to_first_frame_us(line: JsonObject, asked: int) -> int:
    """The trace line's run from the key press to the first frame, in µs (ADR-0001/0003's 16 ms budget): bounded from
    above by the kitten action's request, sent at `asked` before the action runs as a key press would be."""
    return kitten_action_to_handler_us(line, asked) + number(line, "first_frame_us")


def window_rows(kitty: KittyInstance, picker: int, count: int) -> list[str]:
    """The Window picker's or Agent picker's `count` rows in window `picker`, top first, once it shows that many."""
    listed = poll(
        lambda: (
            lines
            if len(lines := [line for line in screen_text_lines(kitty, picker) or [] if WINDOW_ROW in line]) == count
            else None
        )
    )
    assert listed is not None, kitty.screen_text(picker)
    return listed


def open_picker(case: unittest.TestCase, kitty: KittyInstance, source: str) -> int:
    """Open the Picker of the source named `source` over kitty's active window, as its key map runs the kitten; its
    window, once it shows its title."""
    return open_picker_asked(case, kitty, source)[0]


def open_picker_asked(case: unittest.TestCase, kitty: KittyInstance, source: str) -> tuple[int, int]:
    """open_picker, and when the open was asked for (CLOCK_MONOTONIC, ns): right before the kitten action's request."""
    return open_kitten_asked(case, kitty, source, SOURCES[source].title)


def open_kitten_asked(case: unittest.TestCase, kitty: KittyInstance, argument: str, title: str) -> tuple[int, int]:
    """Run the Picker kitten given `argument` over kitty's active window, as its key map runs it: the Picker it opens,
    once it shows `title`, and when the open was asked for (CLOCK_MONOTONIC, ns), right before the kitten action's
    request."""
    before = kitty.window_ids()
    asked = time.monotonic_ns()
    kitty.action("kitten", str(KITTEN), argument)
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
    """session_home for `case`, for its whole run; skips `case` while one of `binaries` is not installed."""
    for binary in binaries:
        if not os.access(binary, os.X_OK):
            case.skipTest(f"{binary} is not installed")
    return case.enterContext(session_home(binaries))


@contextmanager
def session_home(binaries: Sequence[Path]) -> Generator[Path]:
    """An empty temporary home, made the environment's HOME for the private kitty started inside, holding links to
    `binaries` in its ~/.local/bin, with no project roots and that bin's ksession."""
    with tempfile.TemporaryDirectory(prefix="picker-home-") as made:
        home = Path(made)
        bin_dir = home / INSTALL_DIR_IN_HOME
        bin_dir.mkdir(parents=True)
        for binary in binaries:
            (bin_dir / binary.name).symlink_to(binary)
        # The private kitty drops every KITTY_ variable, KITTY_PROJECT_SESSIONS_DIR too, so its Sessions dir is
        # the one under HOME; KSESSION_ variables pass through and would name the user's roots and ksession.
        fake = {"HOME": str(home), "KSESSION_PROJECT_ROOTS": "", "KSESSION_IMPL": str(bin_dir / "ksession")}
        with mock.patch.dict(os.environ, fake):
            yield home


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
        self.kitty = self.enterContext(
            private_kitty(autostart_sidebar=self.autostart_sidebar, extra_conf=self.more_conf())
        )
        for name in self.recipes:
            self.kitty.add_recipe(name, 1)
        for name in (ALPHA, BETA):
            self.kitty.workspaces.switch_to(name)
            self.assertActive(name)
        self.kitty.focus_os_window()

    def more_conf(self) -> tuple[str, ...]:
        """More kitty.conf lines for the private kitty."""
        return ()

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

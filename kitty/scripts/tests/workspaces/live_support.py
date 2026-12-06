"""Live-test support: private kitty instances for the Workspace live tests.

Each instance is a real kitty (an OS window that shows on screen for a moment)
with its own config dir: a kitty.conf carrying this repo's `tab_bar_filter`
and Workspace watcher, plus the test's Workspace recipes in its recipes dir,
so `goto_session` resolves into it. It listens on an abstract socket only the test knows and
gets none of the caller's KITTY_* variables, so the user's kitty is never
touched. Leaving the context always ends the instance and removes its dir.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from kitty_remote.fake_kitty import unused_address
from kitty_remote.live_testing import RC, poll, settled, skip_unless_live, wait_until
from kitty_remote.tree import OSWindow, Tab, Window, dock_window_ids, focused_os_window, windows
from kitty_workspaces.adapter import RECIPE_SUFFIX, RECIPES_DIR, KittyWorkspaces
from kitty_workspaces.kitten_command import kitten_action
from kitty_workspaces.kitty_snapshot import sidebar_window_ids
from kitty_workspaces.transports import SocketTransport

skip_unless_live_workspaces: Final = skip_unless_live("WORKSPACES_LIVE")

REPO: Final = Path(__file__).resolve().parents[3]
WATCHER: Final = REPO / "scripts" / "kitty_workspaces_watcher.py"
AUTOSTART_WATCHER: Final = REPO / "scripts" / "kitty_sidebar_autostart.py"
WHICH_KEY: Final = REPO / "kittens" / "which_key.py"

ALPHA: Final = "alpha"
BETA: Final = "beta proj"
GAMMA: Final = "gamma"

QUIET_S: Final = 0.5
"""How long kitty must stay unchanged (log, Sidebars) before a check that something did not happen."""
_START_TIMEOUT_S: Final = 10.0
_STOP_TIMEOUT_S: Final = 5.0


@dataclass(frozen=True, slots=True)
class KittyInstance(SocketTransport):
    """A private kitty: its remote-control transport plus the files the test owns."""

    config_dir: Path
    log: Path
    """kitty's stdout and stderr, watcher tracebacks included."""

    @property
    def workspaces(self) -> KittyWorkspaces:
        """The Workspaces port on this instance, as the Workspace code uses it."""
        return KittyWorkspaces(self)

    def kitten(self, *subcommand: str) -> None:
        """Run the Workspace kitten as a key binding would (kitten_command)."""
        self.action(*kitten_action(*subcommand))

    def press(self, key: str) -> None:
        """Press `key` (kitty key name, e.g. `j`, `enter`, `escape`) in the window with keyboard focus."""
        # kitty never answers send-key (it could be typing into the asking window).
        self.client.call(self.address, "send-key", {"keys": [key]}, no_response=True)

    def focus_window(self, window_id: int) -> None:
        """Give window `window_id` keyboard focus, as a click into it would."""
        self.client.call(self.address, "focus-window", {"match": f"id:{window_id}"})

    @property
    def recipes_dir(self) -> Path:
        """Where this kitty keeps its Workspace recipes."""
        return self.config_dir / RECIPES_DIR

    def add_recipe(self, name: str, tab_count: int) -> None:
        """A Workspace recipe `name` in the recipes dir: `tab_count` tabs of one shell each."""
        tabs = (f"new_tab {name} {n}\ncd {self.config_dir}\nlaunch\n" for n in range(1, tab_count + 1))
        self.recipes_dir.mkdir(exist_ok=True)
        (self.recipes_dir / f"{name}{RECIPE_SUFFIX}").write_text("".join(tabs))


@contextmanager
def private_kitty(*, autostart_sidebar: bool = False, extra_watchers: Sequence[Path] = ()) -> Generator[KittyInstance]:
    """A running private kitty with one plain tab; ended and removed on exit, whatever happens.

    `autostart_sidebar` adds the Sidebar auto-start watcher to its kitty.conf, as the user's has;
    `extra_watchers` come after this repo's watchers.
    """
    with tempfile.TemporaryDirectory(prefix="ws-live-") as scratch:
        config_dir = Path(scratch)
        conf = _kitty_conf(autostart_sidebar=autostart_sidebar, extra_watchers=extra_watchers)
        (config_dir / "kitty.conf").write_text(conf)
        address = unused_address()
        with _running([_binary("kitty"), "--listen-on", address], address, config_dir, "kitty.log") as instance:
            yield instance


@contextmanager
def private_drawer(host: KittyInstance) -> Generator[KittyInstance]:
    """A Drawer (`kitten quick-access-terminal`) drawn with `host`'s kitty.conf; ended on exit, whatever happens."""
    name = f"ws-live-drawer-{os.getpid()}"
    address = f"unix:@{name}"
    argv = [
        _binary("kitten"),
        "quick-access-terminal",
        "--override",
        f"kitty_conf={host.config_dir / 'kitty.conf'}",
        "--instance-group",
        name,
        "--listen-on",
        address,
    ]
    with _running(argv, address, host.config_dir, "drawer.log") as drawer:
        yield drawer


def dock_text(instance: KittyInstance, window_id: int, *, ansi: bool = False) -> str:
    """The text on screen in window `window_id` (e.g. the Sidebar dock), one line per screen row.

    `ansi` keeps the styling as SGR escape codes.
    """
    payload = {"match": f"id:{window_id}", "extent": "screen", "ansi": ansi}
    return cast("str", RC.call(instance.address, "get-text", payload))


def open_which_key(instance: KittyInstance, kitten: Path = WHICH_KEY) -> int:
    """Open the which-key popup `kitten` over the active window as this repo's ctrl+space map does; its window id, once it is drawn and reading keys.

    The map runs through `action`: `send-key` reaches the program in a window, never kitty's key maps.
    """
    name, *args = _real_conf_line("map ctrl+space").split()[2:]
    before = {window["id"] for window in windows(instance.ls())}
    instance.action(name, *(str(kitten) if arg == str(WHICH_KEY) else arg for arg in args))
    popup = poll(lambda: next((window["id"] for window in windows(instance.ls()) if window["id"] not in before), None))
    if popup is None:
        raise RuntimeError("the which-key popup never opened")
    if not wait_until(lambda: bool(dock_text(instance, popup).strip())):
        raise RuntimeError("the which-key popup never drew")
    return popup


def which_key_with_chord(instance: KittyInstance, key: str, action: str) -> Path:
    """A copy of the which-key kitten in the instance's config dir, its spec ending in one more top-level chord; its which_key.py."""
    root = instance.config_dir / "which-key"
    kittens = root / "kittens"
    shutil.copytree(WHICH_KEY.parent, kittens, ignore=shutil.ignore_patterns("__pycache__"))
    # The kitten imports the Workspace model from <its dir>/../scripts.
    (root / "scripts").symlink_to(REPO / "scripts")
    chord = {"key": key, "action": action, "desc": action}
    with (kittens / "which_key_spec.py").open("a") as spec:
        spec.write(f"\nSPEC.append({chord!r})\n")
    return kittens / WHICH_KEY.name


def columns(window: Window) -> int:
    """The window's width in cells; `ls` sends it, the tree's Window type leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["columns"])


def screen_lines(window: Window) -> int:
    """The window's height in cells; `ls` sends it, the tree's Window type leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["lines"])


def active_tab(os_window: OSWindow) -> Tab:
    return next(tab for tab in os_window["tabs"] if tab["is_active"])


def tab_sessions(tab: Tab) -> set[str]:
    """The `session_name`s of the tab's windows, docks left out."""
    docks = dock_window_ids(tab)
    return {window["session_name"] for window in tab["windows"] if window["id"] not in docks}


def sidebar_placements(tree: Sequence[OSWindow]) -> list[tuple[int, int]]:
    """(OS window id, Sidebar window id) for every Sidebar, by the OS window it is docked in."""
    sidebars = set(sidebar_window_ids(tree))
    return [
        (os_window["id"], window_id)
        for os_window in tree
        for tab in os_window["tabs"]
        for window_id in dock_window_ids(tab) & sidebars
    ]


@skip_unless_live_workspaces
class LiveWorkspaceTestCase(unittest.TestCase):
    """A private kitty holding one plain tab, with the recipes alpha (2 tabs), `beta proj` (2 tabs) and gamma (1 tab)."""

    kitty: KittyInstance

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty())
        self.kitty.add_recipe(ALPHA, 2)
        self.kitty.add_recipe(BETA, 2)
        self.kitty.add_recipe(GAMMA, 1)

    def open(self, *names: str) -> None:
        for name in names:
            self.kitty.workspaces.switch_to(name)

    def os_window(self) -> OSWindow:
        """The OS window kitty acts on."""
        os_window = focused_os_window(self.kitty.ls())
        assert os_window is not None, "kitty has no OS window"
        return os_window

    def open_os_window(self) -> int:
        """Open a second OS window and wait until kitty acts on it; its id."""
        first = self.os_window()["id"]
        self.kitty.action("new_os_window")
        self.assertTrue(wait_until(lambda: self.os_window()["id"] != first), "kitty never acted on the new OS window")
        return self.os_window()["id"]

    def active_tab(self) -> Tab:
        return active_tab(self.os_window())

    def active_sessions(self) -> set[str]:
        return tab_sessions(self.active_tab())

    def active_workspace(self) -> str | None:
        """The active Workspace as the Workspace code reads it."""
        snapshot = self.kitty.workspaces.os_window(None)
        assert snapshot is not None, "kitty has no OS window"
        return snapshot.active_workspace

    def tabs_of(self, session: str) -> list[int]:
        return [tab["id"] for tab in self.os_window()["tabs"] if tab_sessions(tab) == {session}]

    def tab_ids(self) -> list[int]:
        return [tab["id"] for tab in self.os_window()["tabs"]]

    def close_active_workspace(self) -> None:
        """`close_session .`, then wait for kitty to close the windows on its next loop tick."""
        (closing,) = self.active_sessions()
        self.kitty.action("close_session", ".")
        self.assertTrue(wait_until(lambda: not self.tabs_of(closing)), f"{closing} stayed open")

    def sidebar_docked_in(self, os_window_id: int) -> int:
        """The id of the one Sidebar, once it is docked in OS window `os_window_id` and stays there alone."""

        def placements() -> list[tuple[int, int]]:
            return sidebar_placements(self.kitty.ls())

        arrived = wait_until(lambda: [os_window for os_window, _ in placements()] == [os_window_id])
        self.assertTrue(arrived, f"Sidebars (OS window, window): {placements()}, none alone in {os_window_id}")
        ((os_window, sidebar),) = settled(placements, QUIET_S)
        self.assertEqual(os_window, os_window_id, "the Sidebar did not stay")
        return sidebar

    def assertSidebarGone(self) -> None:
        self.assertTrue(wait_until(lambda: not self.kitty.workspaces.sidebar_window_ids()), "the Sidebar stayed")


def _kitty_conf(*, autostart_sidebar: bool, extra_watchers: Sequence[Path]) -> str:
    watchers = ((WATCHER, AUTOSTART_WATCHER) if autostart_sidebar else (WATCHER,)) + tuple(extra_watchers)
    return "\n".join(
        (
            "# Private kitty for the Workspace live tests (scripts/tests/workspaces/live_support.py).",
            "shell /bin/sh",
            "confirm_os_window_close 0",
            "allow_remote_control socket-only",
            "update_check_interval 0",
            _real_conf_line("tab_bar_filter"),
            *(f"watcher {watcher}" for watcher in watchers),
            "",
        )
    )


def _real_conf_line(option: str) -> str:
    """The line setting `option` in this repo's kitty.conf, so the tests run the user's setting."""
    lines = (REPO / "kitty.conf").read_text().splitlines()
    return next(line for line in lines if line.startswith(f"{option} "))


@contextmanager
def _running(argv: Sequence[str], address: str, config_dir: Path, log_name: str) -> Generator[KittyInstance]:
    """kitty started by `argv`, once it answers on `address`; stopped on exit, whatever happens."""
    log = config_dir / log_name
    with log.open("wb") as log_file:
        process = subprocess.Popen(
            argv,
            env=_isolated_env(config_dir),
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        if not wait_until(lambda: RC.is_listening(address) and bool(RC.ls(address)), _START_TIMEOUT_S):
            raise RuntimeError(f"private kitty never listened on {address}; its log:\n{log.read_text()}")
        yield KittyInstance(address, RC, config_dir, log)
    finally:
        _stop(process)


def _isolated_env(config_dir: Path) -> dict[str, str]:
    """The caller's environment without its kitty's variables; config and caches (kitty's, XDG's) in `config_dir`."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("KITTY_")}
    env["KITTY_CONFIG_DIRECTORY"] = str(config_dir)
    env["KITTY_CACHE_DIRECTORY"] = str(config_dir / "cache")
    env["XDG_CACHE_HOME"] = str(config_dir / "cache")
    return env


def _binary(name: str) -> str:
    binary = shutil.which(name)
    if binary is None:
        raise RuntimeError(f"{name} is not on PATH")
    return binary


def _stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()

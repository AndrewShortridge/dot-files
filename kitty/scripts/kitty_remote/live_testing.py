"""Test support for the live suites (Workspaces, Drawer, float, which-key): private kitty instances, waiting on them and typing into them.

A private kitty is a real kitty (an OS window that shows on screen for a
moment) with its own config dir holding a kitty.conf the test writes. It
listens on an abstract socket only the test knows and gets none of the
caller's KITTY_* variables, so the user's kitty is never touched. Leaving its
context always ends the instance and removes its dir. Suites add their own
kitty.conf lines (watchers, the user's settings via `real_conf_line`) and
subclass `KittyInstance` for their own ports.

Lives in the shared package next to fake_kitty for the same reason: scripts/tests
has no package name of its own to import it by.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from collections.abc import Callable, Generator, Mapping, Sequence, Set
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Final, Self, TypeVar, cast

from kitty_remote.client import KittyRemoteControl, RemoteControlError
from kitty_remote.fake_kitty import unused_address
from kitty_remote.tree import OSWindow, Window, focused_os_window, windows

RC: Final = KittyRemoteControl()
POLL_INTERVAL_S: Final = 0.02
QUIET_S: Final = 0.5
"""How long kitty must stay unchanged (log, screens) before a check that something did not happen."""
REPO: Final = Path(__file__).resolve().parents[2]
WHICH_KEY: Final = REPO / "kittens" / "which_key.py"
_START_TIMEOUT_S: Final = 10.0
_STOP_TIMEOUT_S: Final = 5.0
_LOG_ERRORS: Final = ("Traceback", "Error")
_FOCUS_RETRY_S: Final = 0.25
_SIZES_KITTEN_NAME: Final = "os_window_sizes.py"
_SIZES_KITTEN: Final = '''\
"""No-UI kitten for the live tests (kitty_remote.live_testing): writes every OS window's pixel size as JSON."""
import json
import os

from kitty.fast_data_types import get_os_window_size


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    sizes = {}
    for os_window_id in boss.os_window_map:
        size = get_os_window_size(os_window_id)
        if size is not None:
            sizes[os_window_id] = [size["width"], size["height"]]
    with open(args[1] + ".new", "w") as out:
        json.dump(sizes, out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''
_size_reads = count()
_T = TypeVar("_T")
_Case = TypeVar("_Case", bound=type[unittest.TestCase])


def skip_unless_live(env_var: str) -> Callable[[_Case], _Case]:
    """Skip the test case unless `env_var` is `1` in a Wayland session: live tests put real windows on screen."""
    enabled = os.environ.get(env_var) == "1" and bool(os.environ.get("WAYLAND_DISPLAY"))
    return unittest.skipUnless(enabled, f"needs {env_var}=1 and a Wayland session")


def poll(probe: Callable[[], _T | None], timeout_s: float = 3.0, interval_s: float = POLL_INTERVAL_S) -> _T | None:
    """The first non-None `probe()`, or None once `timeout_s` passes."""
    deadline = time.monotonic() + timeout_s
    while True:
        result = probe()
        if result is not None or time.monotonic() >= deadline:
            return result
        time.sleep(interval_s)


def wait_until(condition: Callable[[], bool], timeout_s: float = 3.0) -> bool:
    """Whether `condition()` came true within `timeout_s`."""
    return poll(lambda: True if condition() else None, timeout_s) is not None


def settled(probe: Callable[[], _T], quiet_s: float = 0.3, timeout_s: float = 3.0) -> _T:
    """`probe()` once it has kept its value for `quiet_s` (or `timeout_s` passed), e.g. a window the compositor resizes."""
    deadline = time.monotonic() + timeout_s
    value, since = probe(), time.monotonic()
    while time.monotonic() - since < quiet_s and time.monotonic() < deadline:
        time.sleep(POLL_INTERVAL_S)
        if (current := probe()) != value:
            value, since = current, time.monotonic()
    return value


def type_text(address: str, text: str) -> None:
    """Type `text` into the active window of the kitty on `address`, as if from its keyboard."""
    RC.call(address, "send-text", {"data": f"text:{text}"})


def real_conf_line(option: str) -> str:
    """The line setting `option` in this repo's kitty.conf, so a private kitty runs the user's setting.

    kitty.conf writes the home directory `~/`, which kitty expands at the start of a word of an action or of a path
    option. The line is returned as kitty reads it, with that expanded.
    """
    lines = (REPO / "kitty.conf").read_text().splitlines()
    line = next(line for line in lines if line.startswith(f"{option} "))
    return re.sub(r"(?<!\S)~/", lambda _: f"{Path.home()}/", line)


def columns(window: Window) -> int:
    """The window's width in cells; `ls` sends it, the tree's Window type leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["columns"])


def screen_lines(window: Window) -> int:
    """The window's height in cells; `ls` sends it, the tree's Window type leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["lines"])


@dataclass(frozen=True, slots=True)
class KittyInstance:
    """A private kitty: its remote-control address plus the files the test owns."""

    address: str
    client: KittyRemoteControl
    config_dir: Path
    log: Path
    """kitty's stdout and stderr, watcher and kitten tracebacks included."""

    @classmethod
    @contextmanager
    def private(cls, conf_lines: Sequence[str] = (), *, prefix: str = "kitty-live-") -> Generator[Self]:
        """A running private kitty with one plain tab, its kitty.conf ending in `conf_lines`; ended and removed on exit."""
        with tempfile.TemporaryDirectory(prefix=prefix) as scratch:
            config_dir = Path(scratch)
            (config_dir / "kitty.conf").write_text(_kitty_conf(conf_lines))
            address = unused_address()
            with cls.running([binary("kitty"), "--listen-on", address], address, config_dir, "kitty.log") as instance:
                yield instance

    @classmethod
    @contextmanager
    def running(cls, argv: Sequence[str], address: str, config_dir: Path, log_name: str) -> Generator[Self]:
        """kitty started by `argv` with its config in `config_dir`, once it answers on `address`; stopped on exit, whatever happens."""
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
            yield cls(address, RC, config_dir, log)
        finally:
            _stop(process)

    def ls(self) -> list[OSWindow]:
        return self.client.ls(self.address)

    def action(self, name: str, *args: str) -> None:
        """Run a mappable action as a key binding would, on kitty's active window."""
        self.client.action(self.address, name, *args)

    def close_window(self, window_id: int) -> None:
        self.client.close_window(self.address, f"id:{window_id}")

    def press(self, key: str, window_id: int | None = None) -> None:
        """Press `key` (kitty key name, e.g. `j`, `enter`, `escape`) in window `window_id`, default the one with keyboard focus.

        The key reaches the program in the window, never kitty's key maps.
        """
        payload: dict[str, object] = {"keys": [key]}
        if window_id is not None:
            payload["match"] = f"id:{window_id}"
        # kitty never answers send-key (it could be typing into the asking window).
        self.client.call(self.address, "send-key", payload, no_response=True)

    def focus_window(self, window_id: int) -> None:
        """Give window `window_id` keyboard focus, as a click into it would."""
        self.client.call(self.address, "focus-window", {"match": f"id:{window_id}"})

    def focus_os_window(self, timeout_s: float = 5.0) -> None:
        """Give this kitty's OS window compositor focus, as a click on it would, and wait until kitty reports it focused.

        A private kitty opens while the user works elsewhere, so the compositor may never focus it; anything that
        cancels on focus loss (the which-key popup) needs it first. Raises RuntimeError if the compositor refuses.
        """

        def focused() -> bool | None:
            tree = self.ls()
            if any(os_window["is_focused"] for os_window in tree):
                return True
            # kitty asks the compositor to focus the window's OS window; it may need asking again.
            active = (
                window["id"]
                for os_window in tree
                for tab in os_window["tabs"]
                if tab["is_active"]
                for window in tab["windows"]
                if window["is_active"]
            )
            if (window_id := next(active, None)) is not None:
                self.focus_window(window_id)
            return None

        if poll(focused, timeout_s, _FOCUS_RETRY_S) is None:
            raise RuntimeError(f"the compositor never gave the private kitty's OS window focus within {timeout_s} s")

    def os_window_sizes(self) -> dict[int, tuple[int, int]]:
        """Every OS window's (width, height) in pixels, read in kitty's process: remote control has no OS window size."""
        kitten = self.config_dir / _SIZES_KITTEN_NAME
        if not kitten.exists():
            kitten.write_text(_SIZES_KITTEN)
        out = self.config_dir / f"os-window-sizes-{next(_size_reads)}.json"
        self.action("kitten", str(kitten), str(out))
        if not wait_until(out.exists):
            raise RuntimeError(f"the OS window size kitten never answered; kitty's log:\n{self.log.read_text()}")
        sizes = cast("dict[str, list[int]]", json.loads(out.read_text()))
        out.unlink()
        return {int(os_window_id): (width, height) for os_window_id, (width, height) in sizes.items()}

    def settle(self, timeout_s: float = 10.0) -> dict[int, tuple[int, int]]:
        """The OS windows' sizes (`os_window_sizes`) once they have kept them for QUIET_S: the compositor re-tiles
        a private kitty as test windows open and close; take baselines after this."""
        return settled(self.os_window_sizes, QUIET_S, timeout_s)

    def window_ids(self) -> set[int]:
        """Every window's id, docks and overlays included."""
        return {window["id"] for window in windows(self.ls())}

    def opened_since(self, before: Set[int], timeout_s: float = 3.0) -> int | None:
        """The first window not in `before` (from `window_ids`) once one opens, or None after `timeout_s`."""
        return poll(lambda: next(iter(self.window_ids() - before), None), timeout_s)

    def window(self, window_id: int) -> Window | None:
        """Window `window_id`, or None once it is closed."""
        return next((window for window in windows(self.ls()) if window["id"] == window_id), None)

    def active_window(self) -> int | None:
        """The active window of the active tab of the OS window kitty acts on: where its keyboard input goes."""
        os_window = focused_os_window(self.ls())
        if os_window is None:
            return None
        tab = next((tab for tab in os_window["tabs"] if tab["is_active"]), None)
        return None if tab is None else next((w["id"] for w in tab["windows"] if w["is_active"]), None)

    def size(self, window_id: int) -> tuple[int, int]:
        """Window `window_id`'s (columns, lines) in cells; fails the test if it is closed."""
        window = self.window(window_id)
        if window is None:
            raise AssertionError(f"window {window_id} is closed")
        return columns(window), screen_lines(window)

    def screen_text(self, window_id: int, *, ansi: bool = False) -> str:
        """The text on screen in window `window_id`, one line per screen row; `ansi` keeps the styling as SGR codes."""
        payload = {"match": f"id:{window_id}", "extent": "screen", "ansi": ansi}
        return cast("str", self.client.call(self.address, "get-text", payload))

    def quiet_log(self) -> str:
        """kitty's log once nothing has been added to it for QUIET_S."""
        return settled(self.log.read_text, QUIET_S)


class LiveKittyTestCase(unittest.TestCase):
    """Assertions on private kitty instances."""

    def assertLogClean(self, kitty: KittyInstance) -> None:
        """kitty's log, once quiet, holds no traceback and no error."""
        log = kitty.quiet_log()
        for mark in _LOG_ERRORS:
            self.assertNotIn(mark, log, f"kitty logged {mark!r}:\n{log}")


def retry_on_compositor_resize(kitty: KittyInstance, step: Callable[[], None]) -> None:
    """Run `step`, which takes its own baselines and asserts; once more if it failed while the compositor resized kitty.

    The compositor re-tiles a private kitty's OS window as test windows open and close, which resizes (SIGWINCHes)
    every pane: a failure while the OS window's size changed is the compositor's, not the code's. `step` then reruns
    from settled sizes; a second failure fails the test, naming the compositor if it resized the window again.
    Assertion failures inside a `subTest` never reach here: keep `subTest` outside `step`.
    """
    before = kitty.settle()
    try:
        step()
    except AssertionError:
        if kitty.os_window_sizes() == before:
            raise
    else:
        return
    before = kitty.settle()
    try:
        step()
    except AssertionError as error:
        if (after := kitty.os_window_sizes()) != before:
            raise AssertionError(
                f"the compositor resized kitty's OS window in both tries: {before} -> {after}"
            ) from error
        raise


def open_which_key(kitty: KittyInstance, kitten: Path = WHICH_KEY) -> int:
    """Open the which-key popup `kitten` over the active window as this repo's ctrl+space map does; its window id, once it is drawn and reading keys.

    The map (the float kitten launching `kitten` as its box) runs through `action`: `send-key` reaches the program
    in a window, never kitty's key maps. Drawn means after the popup's delay, in the box it asked for. The popup
    cancels when its window loses focus, so kitty's OS window gets compositor focus first.
    """
    kitty.focus_os_window()
    name, *args = real_conf_line("map ctrl+space").split()[2:]
    before = kitty.window_ids()
    kitty.action(name, *(str(kitten) if arg == str(WHICH_KEY) else arg for arg in args))
    popup = kitty.opened_since(before)
    if popup is None:
        raise RuntimeError("the which-key popup never opened")

    def drawn() -> bool | None:
        try:
            return True if kitty.screen_text(popup).strip() else None
        except RemoteControlError:
            return False  # closed

    shown = poll(drawn)
    if shown is None:
        raise RuntimeError("the which-key popup never drew")
    if not shown:
        focused = any(os_window["is_focused"] for os_window in kitty.ls())
        raise RuntimeError(f"the which-key popup closed before it drew (kitty's OS window focused: {focused})")
    return popup


def binary(name: str) -> str:
    """The path of the executable `name` on PATH."""
    found = shutil.which(name)
    if found is None:
        raise RuntimeError(f"{name} is not on PATH")
    return found


def _kitty_conf(conf_lines: Sequence[str]) -> str:
    return "\n".join(
        (
            "# Private kitty for a live test (scripts/kitty_remote/live_testing.py).",
            "shell /bin/sh",
            "confirm_os_window_close 0",
            "allow_remote_control socket-only",
            "update_check_interval 0",
            *conf_lines,
            "",
        )
    )


def _isolated_env(config_dir: Path) -> dict[str, str]:
    """The caller's environment without its kitty's variables; config, caches, state and runtime dir in `config_dir`.

    The private runtime and state dirs keep a private kitty off the user's Main kitty lock and Workspace snapshots.
    It still reaches the caller's Wayland and D-Bus sockets, by their absolute paths.
    """
    env = {key: value for key, value in os.environ.items() if not key.startswith("KITTY_")}
    env["KITTY_CONFIG_DIRECTORY"] = str(config_dir)
    env["KITTY_CACHE_DIRECTORY"] = str(config_dir / "cache")
    env["XDG_CACHE_HOME"] = str(config_dir / "cache")
    env["XDG_STATE_HOME"] = str(config_dir / "state")
    if real_runtime := os.environ.get("XDG_RUNTIME_DIR"):
        if (display := env.get("WAYLAND_DISPLAY")) and not os.path.isabs(display):
            env["WAYLAND_DISPLAY"] = os.path.join(real_runtime, display)
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={os.path.join(real_runtime, 'bus')}")
    runtime = config_dir / "runtime"
    runtime.mkdir(mode=0o700, exist_ok=True)
    env["XDG_RUNTIME_DIR"] = str(runtime)
    return env


def _stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()

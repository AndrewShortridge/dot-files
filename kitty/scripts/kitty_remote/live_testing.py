"""Test support for the live suites (Workspaces, Drawer, float, which-key): private kitty instances, waiting on them and typing into them.

A private kitty is a real kitty (an OS window that shows on screen for a
moment) with its own config dir holding a kitty.conf the test writes. It
listens on an abstract socket only the test knows and gets none of the
caller's KITTY_* variables, so the user's kitty is never touched. Its bell
never leaves it: no sound and no urgency request, whatever a test or a program
rings. Leaving its context always ends the instance and removes its dir.
Suites add their own kitty.conf lines (watchers, the user's settings via
`real_conf_line`) and subclass `KittyInstance` for their own ports.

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
from typing import Final, Literal, Self, TypedDict, TypeVar, cast

from kitty_remote.client import KittyRemoteControl, RemoteControlError
from kitty_remote.fake_kitty import unused_address
from kitty_remote.tree import OSWindow, Window, focused_os_window, windows

RC: Final = KittyRemoteControl()
POLL_INTERVAL_S: Final = 0.02
QUIET_S: Final = 0.5
"""How long kitty must stay unchanged (log, screens) before a check that something did not happen."""
REPO: Final = Path(__file__).resolve().parents[2]
_START_TIMEOUT_S: Final = 10.0
_STOP_TIMEOUT_S: Final = 5.0
_LOG_ERRORS: Final = ("Traceback", "Error")
_FOCUS_RETRY_S: Final = 0.25
_SIZES_KITTEN_NAME: Final = "os_window_sizes.py"
_SIZES_KITTEN: Final = '''\
"""No-UI kitten for the live tests (kitty_remote.live_testing): writes every OS window's pixel size as JSON, with
whether kitty has applied it: its panes are laid out in the framebuffer the compositor gave it."""
import json
import os

from kitty.fast_data_types import get_os_window_size, viewport_for_window


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    sizes = {}
    for os_window_id in boss.os_window_map:
        size = get_os_window_size(os_window_id)
        if size is not None:
            viewport = viewport_for_window(os_window_id)[2:4]
            applied = list(viewport) == [size["framebuffer_width"], size["framebuffer_height"]]
            sizes[os_window_id] = [size["width"], size["height"], applied]
    with open(args[1] + ".new", "w") as out:
        json.dump(sizes, out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''
_TAB_TITLES_KITTEN_NAME: Final = "tab_titles.py"
_TAB_TITLES_KITTEN: Final = '''\
"""No-UI kitten for the live tests (kitty_remote.live_testing): writes every shown tab's title as JSON."""
import json
import os

from kitty.tab_bar import apply_title_template


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    titles = {}
    for tab_manager in boss.os_window_map.values():
        for index, tab in enumerate(tab_manager.tabs_to_be_shown_in_tab_bar, 1):
            data = tab.data_for_tab_bar(tab is tab_manager.active_tab)
            titles[tab.id] = apply_title_template(tab_manager.tab_bar.draw_data, data, index)
    with open(args[1] + ".new", "w") as out:
        json.dump(titles, out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''
_BELLS_KITTEN_NAME: Final = "bells.py"
_BELLS_KITTEN: Final = '''\
"""No-UI kitten for the live tests (kitty_remote.live_testing): writes as JSON how many times kitty has rung the bell
through Boss.mappings.ring_bell since this kitten first ran, counting from then on: kitty's own rule for a key a
keyboard mode does not hold (`on_unknown beep`) and the Leader chord's launcher both ring through it. The count goes
on to kitty's ring_bell, which the private kitty's kitty.conf keeps silent."""
import json
import os


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    mappings = boss.mappings
    original = mappings.ring_bell
    if not hasattr(original, "rung"):
        def counted():
            counted.rung += 1
            original()

        counted.rung = 0
        mappings.ring_bell = counted
    with open(args[1] + ".new", "w") as out:
        json.dump(mappings.ring_bell.rung, out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''
_KEYS_KITTEN_NAME: Final = "dispatch_keys.py"
_KEYS_KITTEN: Final = '''\
"""No-UI kitten for the live tests (kitty_remote.live_testing): hands key presses to kitty's key dispatch, making the
focus changes, file writes and kitty actions among them with kitty's own calls and running each stretch after a pause
from kitty's timer, then writes as JSON kitty's child processes from before and after, the time.monotonic() just
before the first step, how long kitty took to dispatch each press (seconds), and per press the time.time_ns() and
kitty's window ids just before it."""
import json
import os
import time
from functools import partial

from kitty.fast_data_types import GLFW_PRESS, GLFW_RELEASE, add_timer, inject_key


def main(args):
    pass


def children():
    found = []
    for task in os.listdir("/proc/self/task"):
        with open(f"/proc/self/task/{task}/children") as listing:
            found += [int(pid) for pid in listing.read().split()]
    return found


def change_focus(boss, kind, target, os_window_id):
    if kind == "pane":
        boss.switch_focus_to_in_active_tab(target)
    elif kind == "tab":
        boss.set_active_tab(boss.tab_for_id(target))
    elif kind == "os_window":
        type(boss).on_focus(boss, os_window_id, bool(target))
    elif kind == "hold":
        boss.on_focus = lambda os_window_id, focused: None
    else:
        raise ValueError(f"no focus change {kind!r}")


def run(boss, steps, os_window_id, answer):
    for step in steps:
        if step[0] == "focus":
            change_focus(boss, step[1], step[2], os_window_id)
            continue
        if step[0] == "write":
            with open(step[1], "w") as out:
                out.write(step[2])
            continue
        if step[0] == "action":
            boss.combine(step[1], window_for_dispatch=boss.window_id_map.get(step[2]))
            continue
        _, key, shifted_key, mods, text = step
        answer["windows"].append(sorted(boss.window_id_map))
        answer["pressed_ns"].append(time.time_ns())
        started = time.monotonic()
        inject_key(key, shifted_key, 0, mods, GLFW_PRESS, text or None, os_window_id)
        answer["handled"].append(time.monotonic() - started)
        inject_key(key, shifted_key, 0, mods, GLFW_RELEASE, None, os_window_id)


def write(path, answer):
    answer["after"] = children()
    with open(path + ".new", "w") as out:
        json.dump(answer, out)
    os.replace(path + ".new", path)


def run_stretch(boss, stretch, os_window_id, answer, path, last, _timer_id):
    run(boss, stretch, os_window_id, answer)
    if last:
        write(path, answer)


def handle_result(args, answer, target_window_id, boss):
    with open(args[2]) as presses:
        steps = json.load(presses)
    os_window_id = boss.active_window.os_window_id
    stretches, offsets = [[]], [0.0]
    for step in steps:
        if step[0] == "pause":
            stretches.append([])
            offsets.append(offsets[-1] + step[1])
        else:
            stretches[-1].append(step)
    found = {"before": children(), "handled": [], "pressed_ns": [], "windows": []}
    # Every later stretch is due its whole offset from now, not from the stretch before: kitty calls due timers in
    # the order they fall due, so a stall of kitty's main thread keeps the stretches in order.
    for index in range(1, len(stretches)):
        last = index == len(stretches) - 1
        stretch = partial(run_stretch, boss, stretches[index], os_window_id, found, args[1], last)
        add_timer(stretch, offsets[index], False)
    found["pressed"] = time.monotonic()
    run(boss, stretches[0], os_window_id, found)
    if len(stretches) == 1:
        write(args[1], found)


handle_result.no_ui = True
'''
SHIFT: Final = 1
"""GLFW_MOD_SHIFT, as a KeyPress's modifiers hold it."""
ALT: Final = 2
"""GLFW_MOD_ALT."""
CTRL: Final = 4
"""GLFW_MOD_CONTROL."""
FUNCTIONAL_KEYS: Final = {
    "escape": 57344,
    "backspace": 57347,
    "up": 57352,
    "f7": 57370,
    "f8": 57371,
    "f9": 57372,
    "left_shift": 57441,
    "left_control": 57442,
}
"""kitty 0.51.1's codes (kitty.fast_data_types.GLFW_FKEY_*) for the functional keys the tests press, under kitty's key
names: a plain-Python process cannot import kitty.fast_data_types."""
_US_SHIFTED: Final[dict[str, str]] = dict(zip('?|_{}:"<>~!@#$%^&*()+', "/\\-[];',.`1234567890=", strict=True))
"""Characters a US keyboard types with shift, each with the key it is typed on."""
_kitten_reads = count()
_T = TypeVar("_T")
_Case = TypeVar("_Case", bound=type[unittest.TestCase])


@dataclass(frozen=True, slots=True)
class KeyPress:
    """A key press as kitty's key callback receives it (GLFW): the key's code, the code it has with shift held (0 if
    the same), the modifiers held (SHIFT, CTRL), and the text it types (empty for none)."""

    key: int
    shifted_key: int = 0
    mods: int = 0
    text: str = ""

    @classmethod
    def typing(cls, character: str) -> KeyPress:
        """The press that types `character` on a US keyboard: shifted for capitals and the shifted symbols."""
        if character in _US_SHIFTED:
            return cls(ord(_US_SHIFTED[character]), ord(character), SHIFT, character)
        if character.isupper():
            return cls(ord(character.lower()), ord(character), SHIFT, character)
        return cls(ord(character), text=character)


@dataclass(frozen=True, slots=True)
class FocusChange:
    """A focus change made in kitty's process among the key presses handed to it (KittyInstance.dispatch_keys), in
    the same turn of kitty's main loop, by the call kitty itself makes for it, so no compositor event comes between:

    - `pane`: window `target`, in the active tab, gains focus as a click into it gives it
      (Boss.switch_focus_to_in_active_tab, kitty/mouse.c:949); the window active till then loses it.
    - `tab`: tab `target` becomes the active tab as a click on it in the tab bar makes it (Boss.set_active_tab).
    - `os_window`: the compositor's focus callback for the OS window the keys go to (Boss.on_focus, kitty/glfw.c:1002),
      `target` 1 for focus gained and 0 for focus lost to another app.
    - `hold`: from then on kitty drops the compositor's focus callbacks (GLFW calls Boss.on_focus by name, so a no-op
      set on the Boss shadows it), as if no other app took focus while the test runs: a window's focus changes only
      by kitty's own doing (a pane, a tab, a window closing) between two turns. `target` is not read.
    """

    kind: Literal["pane", "tab", "os_window", "hold"]
    target: int = 0


@dataclass(frozen=True, slots=True)
class Pause:
    """A pause among the key presses handed to kitty (KittyInstance.dispatch_keys): kitty's main loop, its timers
    included, runs between the steps before it and the steps after it. The steps after it run from kitty's timer
    once the pauses up to it, added up, have passed since the first step: a pause is not a least gap between two
    keys, since a stretch of steps that runs long shortens the gap to the next (a test that needs a gap measures it,
    KeysHandled.pressed_ns), and the steps keep their order however long kitty's main thread stalls, since kitty
    calls due timers in the order they fall due."""

    seconds: float


@dataclass(frozen=True, slots=True)
class Write:
    """A file written in kitty's process among the key presses handed to it (KittyInstance.dispatch_keys), where it
    stands, in the same turn of kitty's main loop: from this step on, file `path` holds `text`. No timer of kitty's
    runs between the steps around it, so a source file changes mid-chord with no wait falling due meanwhile."""

    path: Path
    text: str


@dataclass(frozen=True, slots=True)
class Action:
    """A kitty action run in kitty's process among the key presses handed to it (KittyInstance.dispatch_keys), where
    it stands, in the same turn of kitty's main loop, as a map runs it (Boss.combine): `definition` as kitty.conf's
    map writes it, against window `window_id`, or kitty's active window for 0."""

    definition: str
    window_id: int = 0


Step = KeyPress | FocusChange | Pause | Write | Action
"""What KittyInstance.dispatch_keys hands kitty, one after another."""


@dataclass(frozen=True, slots=True)
class KeysHandled:
    """What handing key presses to kitty's key dispatch did (KittyInstance.handle_keys).

    `started`: the ids of the processes kitty started meanwhile (running or not yet reaped). `pressed`: kitty's
    `time.monotonic()` (CLOCK_MONOTONIC, the clock a stamp taken in kitty's process reads) just before the first
    press. `handled_s`: per press, in order, the seconds kitty's main thread took to dispatch it, its maps, keyboard
    modes and the no-UI kittens they run included; releases are left out. `pressed_ns`: per press, kitty's
    `time.time_ns()` just before it, the clock a window's `created_at` in `ls` reads. `windows`: per press, the ids of
    kitty's windows just before it.
    """

    started: frozenset[int]
    pressed: float
    handled_s: tuple[float, ...]
    pressed_ns: tuple[int, ...]
    windows: tuple[frozenset[int], ...]


class _KeysAnswer(TypedDict):
    """The JSON the key kitten (_KEYS_KITTEN) writes."""

    before: list[int]
    after: list[int]
    pressed: float
    handled: list[float]
    pressed_ns: list[int]
    windows: list[list[int]]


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


def screen_text_lines(kitty: KittyInstance, window_id: int) -> list[str] | None:
    """The lines on screen in window `window_id`; None while kitty cannot read them."""
    try:
        return kitty.screen_text(window_id).splitlines()
    except RemoteControlError:
        return None


def shows(kitty: KittyInstance, window_id: int, text: str) -> bool | None:
    """True when a line on screen in window `window_id` holds `text`; None otherwise, for `poll`."""
    lines = screen_text_lines(kitty, window_id)
    return True if lines is not None and any(text in line for line in lines) else None


def foreground(kitty: KittyInstance, window_id: int) -> list[list[str]]:
    """The command lines of window `window_id`'s foreground processes, as `ls` reads them; none once it is gone."""
    window = kitty.window(window_id)
    return [] if window is None else foreground_commands(window)


def shell_runs(kitty: KittyInstance, window_id: int, command: str, runs: Sequence[str], timeout_s: float = 3.0) -> bool:
    """Type `command` into window `window_id`'s shell; whether its foreground process runs `runs` within
    `timeout_s`."""
    kitty.send_text(f"{command}\r", window_id)
    return wait_until(lambda: list(runs) in foreground(kitty, window_id), timeout_s)


def real_conf_line(option: str) -> str:
    """The line setting `option` in this repo's kitty.conf, so a private kitty runs the user's setting.

    The line is returned as kitty reads it, its home directory expanded (real_conf_lines).
    """
    return next(iter(real_conf_lines(option)))


def real_conf_lines(option: str) -> tuple[str, ...]:
    """Every line setting `option` in this repo's kitty.conf, in order, for an option kitty takes many times
    (`filter_notification`), so a private kitty runs all of the user's settings.

    kitty.conf writes the home directory `~/`, which kitty expands at the start of a word of an action or of a path
    option. Each line is returned as kitty reads it, with that expanded.
    """
    lines = (REPO / "kitty.conf").read_text().splitlines()
    return tuple(
        re.sub(r"(?<!\S)~/", lambda _: f"{Path.home()}/", line) for line in lines if line.startswith(f"{option} ")
    )


def columns(window: Window) -> int:
    """The window's width in cells; `ls` sends it, the tree's Window type leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["columns"])


def screen_lines(window: Window) -> int:
    """The window's height in cells; `ls` sends it, the tree's Window type leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["lines"])


def created_at(window: Window) -> int:
    """When kitty made the window, its `time.time_ns()` (kitty/window.py); `ls` sends it, the tree's Window type
    leaves it out."""
    return cast("int", cast("Mapping[str, object]", window)["created_at"])


def window_cwd(window: Window) -> str:
    """The working directory of the process kitty started in the window (kitty reads it from /proc, kitty/child.py
    `current_cwd`); `ls` sends it, the tree's Window type leaves it out."""
    return cast("str", cast("Mapping[str, object]", window)["cwd"])


def foreground_commands(window: Window) -> list[list[str]]:
    """The command lines of the window's foreground processes; `ls` sends them, the tree's Window type leaves them
    out."""
    processes = cast("list[Mapping[str, object]]", cast("Mapping[str, object]", window)["foreground_processes"])
    return [cast("list[str]", process["cmdline"]) for process in processes]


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
    def private(
        cls, conf_lines: Sequence[str] = (), *, prefix: str = "kitty-live-", config_files: Sequence[Path] = ()
    ) -> Generator[Self]:
        """A running private kitty with one plain tab, its kitty.conf ending in `conf_lines`; ended and removed on exit.

        `config_files` are copied into its config dir before it starts, for files kitty reads once at start-up,
        such as the tab bar's `tab_bar.py`.
        """
        with tempfile.TemporaryDirectory(prefix=prefix) as scratch:
            config_dir = Path(scratch)
            (config_dir / "kitty.conf").write_text(_kitty_conf(conf_lines))
            for config_file in config_files:
                shutil.copyfile(config_file, config_dir / config_file.name)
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

    def send_text(self, text: str, window_id: int) -> None:
        """Write `text` as given to the program in window `window_id` (`type_text` writes to the focused one).

        `press` sends a named key, encoded for the window's keyboard mode; this sends the bytes unchanged.
        Neither is a key event to kitty: both reach the program, never kitty's key maps.
        """
        self.client.call(self.address, "send-text", {"match": f"id:{window_id}", "data": f"text:{text}"})

    def focus_window(self, window_id: int) -> None:
        """Give window `window_id` keyboard focus, as a click into it would."""
        self.client.call(self.address, "focus-window", {"match": f"id:{window_id}"})

    def focus_tab(self, tab_id: int) -> None:
        """Make tab `tab_id` its OS window's active tab, as a click on it in the tab bar would."""
        self.client.call(self.address, "focus-tab", {"match": f"id:{tab_id}"})

    def focus_os_window(self, timeout_s: float = 5.0, *, window_id: int | None = None) -> None:
        """Give this kitty's OS window compositor focus, as a click on it would, and wait until kitty reports it focused.

        Given `window_id`, the OS window holding that window gets the focus, and the wait lasts until it alone is
        focused; otherwise any OS window of the kitty focused will do.

        A private kitty opens while the user works elsewhere, so the compositor may never focus it; anything that
        cancels on focus loss (the which-key popup) needs it first. Raises RuntimeError if the compositor refuses.
        """

        def focused() -> bool | None:
            tree = self.ls()
            if _focused(tree, window_id):
                return True
            # kitty asks the compositor to focus the window's OS window; it may need asking again.
            target = _active_window_id(tree) if window_id is None else window_id
            if target is not None:
                self.focus_window(target)
            return None

        if poll(focused, timeout_s, _FOCUS_RETRY_S) is None:
            which = "the private kitty's OS window" if window_id is None else f"window {window_id}'s OS window alone"
            raise RuntimeError(f"the compositor never gave {which} focus within {timeout_s} s: {self.ls()}")

    def os_window_sizes(self) -> dict[int, tuple[int, int]]:
        """Every OS window's (width, height) in pixels, read in kitty's process: remote control has no OS window size."""
        return {os_window_id: (width, height) for os_window_id, (width, height, _) in self._os_window_states().items()}

    def _os_window_states(self) -> dict[int, tuple[int, int, bool]]:
        """Every OS window's (width, height) in pixels as the compositor gave it, and whether kitty has applied it.

        kitty applies a new OS window size, laying its panes out again, only after `resize_debounce_time` (0.1 s by
        default); meanwhile it already reports the new size.
        """
        states = cast(
            "dict[str, tuple[int, int, bool]]",
            self.kitten_answer(_SIZES_KITTEN_NAME, _SIZES_KITTEN, "OS window size"),
        )
        return {
            int(os_window_id): (width, height, applied) for os_window_id, (width, height, applied) in states.items()
        }

    def bells(self) -> int:
        """How many times kitty has rung the bell through Boss.mappings.ring_bell, the call kitty's rule for a key a
        keyboard mode does not hold makes, since the first call of this, which starts counting and answers 0."""
        rung = self.kitten_answer(_BELLS_KITTEN_NAME, _BELLS_KITTEN, "bell")
        if not isinstance(rung, int):
            raise TypeError(f"the bell kitten answered {rung!r}, not a count")
        return rung

    def tab_titles(self) -> dict[int, str]:
        """Tab id -> its title as kitty renders it from the tab title templates (SGR codes kept), for every tab a tab
        bar shows, read in kitty's process.

        This is kitty's own title evaluation, as its tab drag preview uses it, not the drawn cells: kitty redraws the
        tab bar only when the OS window renders, which an occluded private kitty never does.
        """
        titles = cast("dict[str, str]", self.kitten_answer(_TAB_TITLES_KITTEN_NAME, _TAB_TITLES_KITTEN, "tab title"))
        return {int(tab_id): title for tab_id, title in titles.items()}

    def dispatch_keys(self, presses: Sequence[Step]) -> frozenset[int]:
        """Hand `presses` (each pressed and released) to kitty's key dispatch, on the active window, as kitty's key
        callback hands it keys (`fast_data_types.inject_key`, undocumented): one after another in one turn of kitty's
        main loop, with no pause between them but where a Pause stands, each FocusChange, Write and Action made where
        it stands. The ids of the processes kitty started meanwhile (running or not yet reaped).

        `press` and `send_text` write to the program; these are key events, so kitty's maps and keyboard modes see them.
        """
        return self.handle_keys(presses).started

    def handle_keys(self, presses: Sequence[Step]) -> KeysHandled:
        """dispatch_keys, also timing kitty's dispatch of each key press in kitty's process (KeysHandled)."""
        keys = self.config_dir / f"key-presses-{next(_kitten_reads)}.json"
        keys.write_text(json.dumps([_step(press) for press in presses]))
        answer = cast("_KeysAnswer", self.kitten_answer(_KEYS_KITTEN_NAME, _KEYS_KITTEN, "key", str(keys)))
        keys.unlink()
        started = frozenset(answer["after"]) - frozenset(answer["before"])
        return KeysHandled(
            started,
            answer["pressed"],
            tuple(answer["handled"]),
            tuple(answer["pressed_ns"]),
            tuple(frozenset(ids) for ids in answer["windows"]),
        )

    def kitten_answer(self, name: str, source: str, what: str, *args: str) -> object:
        """The JSON a no-UI kitten (`source`, kept in the config dir as `name`) writes from inside kitty's process,
        given the file to write it to and `args`.

        Raises RuntimeError, with kitty's log, if the `what` kitten never answers.
        """
        kitten = self.config_dir / name
        if not kitten.exists():
            kitten.write_text(source)
        out = self.config_dir / f"{kitten.stem}-{next(_kitten_reads)}.json"
        self.action("kitten", str(kitten), str(out), *args)
        if not wait_until(out.exists):
            raise RuntimeError(f"the {what} kitten never answered; kitty's log:\n{self.log.read_text()}")
        answer: object = json.loads(out.read_text())
        out.unlink()
        return answer

    def settle(self, timeout_s: float = 10.0) -> dict[int, tuple[int, int]]:
        """The OS windows' sizes (`os_window_sizes`) once they have kept them for QUIET_S and kitty has applied each,
        its panes laid out at it: the compositor re-tiles a private kitty as test windows open and close; take
        baselines after this.

        Raises RuntimeError naming the OS windows whose size kitty never applied within `timeout_s`.
        """
        deadline = time.monotonic() + timeout_s
        while True:
            states = settled(self._os_window_states, QUIET_S, max(deadline - time.monotonic(), 0.0))
            pending = [os_window_id for os_window_id, (_, _, applied) in states.items() if not applied]
            if not pending:
                return {os_window_id: (width, height) for os_window_id, (width, height, _) in states.items()}
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"kitty never applied the size of OS windows {pending} within {timeout_s} s: {states}"
                )

    def window_ids(self) -> set[int]:
        """Every window's id, docks and overlays included."""
        return {window["id"] for window in windows(self.ls())}

    def opened_since(self, before: Set[int], timeout_s: float = 3.0) -> int | None:
        """The first window not in `before` (from `window_ids`) once one opens, or None after `timeout_s`."""
        return poll(lambda: next(iter(self.window_ids() - before), None), timeout_s)

    def window(self, window_id: int) -> Window | None:
        """Window `window_id`, or None once it is closed."""
        return next((window for window in windows(self.ls()) if window["id"] == window_id), None)

    def tab_of(self, window_id: int) -> int:
        """The id of the tab holding window `window_id`."""
        return next(
            tab["id"]
            for os_window in self.ls()
            for tab in os_window["tabs"]
            if any(window["id"] == window_id for window in tab["windows"])
        )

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

    def window_text(self, window_id: int) -> str:
        """The text window `window_id` holds, its scrollback too: what a short window scrolled off its screen."""
        payload = {"match": f"id:{window_id}", "extent": "all"}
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
            "enable_audio_bell no",
            "window_alert_on_bell no",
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


def _focused(tree: Sequence[OSWindow], window_id: int | None) -> bool:
    """Whether some OS window in `tree` is focused or, given `window_id`, the one holding that window alone is."""
    if window_id is None:
        return any(os_window["is_focused"] for os_window in tree)
    return all(
        os_window["is_focused"] == any(window["id"] == window_id for window in windows((os_window,)))
        for os_window in tree
    )


def _active_window_id(tree: Sequence[OSWindow]) -> int | None:
    """The id of the first active window of an active tab in `tree`, if any."""
    active = (
        window["id"]
        for os_window in tree
        for tab in os_window["tabs"]
        if tab["is_active"]
        for window in tab["windows"]
        if window["is_active"]
    )
    return next(active, None)


def _step(press: Step) -> list[object]:
    """`press` as the key kitten (_KEYS_KITTEN) reads it."""
    match press:
        case KeyPress(key=key, shifted_key=shifted_key, mods=mods, text=text):
            return ["key", key, shifted_key, mods, text]
        case FocusChange(kind=kind, target=target):
            return ["focus", kind, target]
        case Pause(seconds=seconds):
            return ["pause", seconds]
        case Write(path=path, text=text):
            return ["write", str(path), text]
        case Action(definition=definition, window_id=window_id):
            return ["action", definition, window_id]


def _stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()

"""Live Leader chord test support: this checkout's ctrl+space map (the launcher) and Chord spec in a private kitty,
the Leader chord's live test cases, and the Which-key popup's screen as kitty holds it.

Shared by the float suite's live tests and the Pickers' and the Workspace suite's (their run.sh put this directory on
PYTHONPATH). Not a test module: unittest discover collects only test_*.py.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence, Set
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import ClassVar, Final, TypedDict, cast
from unittest import TestCase

from float_probe import Probe
from kitty_float.geometry import CellSize, Rect, largest_box
from kitty_float.host import FLOAT_MARK, MARGIN_CELLS
from kitty_float.protocol import BOX_VAR, BoxSize, parse
from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import (
    CTRL,
    FUNCTIONAL_KEYS,
    QUIET_S,
    REPO,
    FocusChange,
    KeyPress,
    KeysHandled,
    KittyInstance,
    LiveKittyTestCase,
    Pause,
    Step,
    poll,
    real_conf_line,
    real_conf_lines,
    screen_text_lines,
    settled,
    shows,
    skip_unless_live,
    type_text,
    wait_until,
)
from leader_chord.chord_code import CHORD_SPEC_MODULE, ChordSpecFile
from leader_chord.level import NumberedCounts, Row, Section
from leader_chord_kitten import LEADER_KEY
from picker_live import WARM_UP, open_picker, private_session_home
from pickers.commands import TITLE as COMMAND_PALETTE
from pickers.launcher import BINARY
from text_cells import cell_width

LIVE_CONFIG: Final = str(Path.home() / ".config" / "kitty")
"""Where kitty.conf's script paths point, the home directory expanded: the live config, which this checkout need not
be."""
SPEC_LIVE_CONFIG: Final = "{_HOME}/.config/kitty"
"""LIVE_CONFIG as the Chord spec's source writes it: inside f-strings, the home directory as its `_HOME`."""
BROKEN_ERROR: Final = "broken on purpose"
"""The error broken_kitten raises."""
PROBE: Final = Path(__file__).with_name("float_probe.py")
"""The kitten that reads a float as kitty sees it."""
STUB_FLOAT_KITTEN: Final = Path(__file__).with_name("stub_float_kitten.py")
"""The kitten that floats a program over kitty's active window through the Float host (claim, open_float)."""
STUB: Final = Path(__file__).with_name("float_stub.py")
"""The stub program a float test floats: it asks for box sizes on keys and logs the sizes it gets."""
WHICH_KEY_BUILD: Final = Path(os.environ.get("CARGO_TARGET_DIR") or REPO / "target") / "release" / "kitty-which-key"
"""This checkout's release build of the Which-key popup's binary, never installed by a test."""
WHICH_KEY_BUILD_COMMAND: Final = "cargo build --release --locked -p kitty_picker --bin kitty-which-key"
"""The command that makes WHICH_KEY_BUILD, from the checkout's root."""
POPUP_PART: Final = ("wait_ended_us", "asked_us", "opened_us", "started_us", "ready_us", "first_frame_us")
"""The `popup` part of a chord's trace line once the binary's report was heard, its parts in order."""
FOCUSED: Final = FocusChange("os_window", 1)
"""kitty's OS window gaining focus: a key press reaches kitty only with focus, so the Target window has it."""
HELD: Final = FocusChange("hold")
"""kitty drops the compositor's focus callbacks from here on: only kitty's own focus changes reach a window."""
ESCAPE: Final = KeyPress(FUNCTIONAL_KEYS["escape"])
NEXT_TURN: Final = Pause(0.0)
"""The next turn of kitty's main loop: a 0 s timer fires in that turn's dispatchTimers, before its parse_input can
remove a window marked for close (kitty 0.51.1 glfw/main_loop.h:28-40, glfw/backend_utils.c:457-497,
child-monitor.c:1675-1689).

Not a way to act with the Which-key popup showing: handle_keys arms every stretch's timer before it hands kitty the
first stretch, so a stretch after NEXT_TURN fell due before a Leader key press in an earlier stretch armed the wait,
and runs first in that same pass over kitty's due timers, before the popup opens. A test that acts once the popup
shows waits for it in a call of its own (open_popup, popup_after), or arms its own 0 s timer in the press's turn."""


def running(binary: Path) -> list[int]:
    """The ids of the processes running `binary` (its real path), any user's that can be read."""
    real = str(binary.resolve())
    found: list[int] = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdecimal():
            with suppress(OSError):  # gone meanwhile, or another user's
                if os.readlink(entry / "exe") == real:
                    found.append(int(entry.name))
    return found


_LAUNCHER_CODE: Final = ("kitten_loading.py", "leader_chord_kitten.py", "leader_chord", "kitty_float", "chord_keys.py")
"""What the Leader chord's launcher runs from scripts/: its kitten, the code kitten_loading loads, and chord_keys."""

_HOOKS_KITTEN_NAME: Final = "window_hooks.py"
_HOOKS_KITTEN: Final = '''\
"""No-UI kitten for the live Leader chord tests (which_key_live.window_hooks): writes as JSON how many focus actions
and close watchers a window carries."""
import json
import os


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    window = boss.window_id_map[int(args[2])]
    with open(args[1] + ".new", "w") as out:
        json.dump([len(window.actions_on_focus_change), len(window.watchers.on_close)], out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''


_FDS_KITTEN_NAME: Final = "kitty_fds.py"
_FDS_KITTEN: Final = """\
'''No-UI kitten for the live Leader chord tests (which_key_live.kitty_fds): writes as JSON what each fd kitty's
process holds open is, sorted, an anonymous one's inode left out.'''
import json
import os
import re


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    kinds = []
    for fd in os.listdir("/proc/self/fd"):
        try:
            kinds.append(re.sub(r"\\[\\d+\\]$", "", os.readlink(f"/proc/self/fd/{fd}")))
        except OSError:  # the listing's own fd, closed by now
            pass
    with open(args[1] + ".new", "w") as out:
        json.dump(sorted(kinds), out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
"""


_CELLS_KITTEN_NAME: Final = "screen_cells.py"
_CELLS_KITTEN: Final = '''\
"""No-UI kitten for the live Which-key popup tests (which_key_live.screen_cells): writes as JSON what kitty holds in
each cell of a window's screen, row by row."""
import json
import os


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    screen = boss.window_id_map[int(args[2])].screen
    rows = []
    for y in range(screen.lines):
        line = screen.line(y)
        rows.append([line[x] for x in range(screen.columns)])
    with open(args[1] + ".new", "w") as out:
        json.dump(rows, out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''


def _into_root(text: str, root: Path) -> str:
    """`text` with its paths into the live config pointing into `root`."""
    return text.replace(f"{LIVE_CONFIG}/", f"{root}/")


def checkout_copy(root: Path, checkout: Path = REPO) -> Path:
    """A copy of `checkout`'s kittens/ in `root`, beside a link to its scripts/; the copy's Chord spec. `checkout` is
    this checkout unless another tree's launcher is to run (the latency bench's --against).

    Keep `root` short: kitty 0.51.1 failed to start a UI kitten from a 61-character path in /tmp ("Out of buffer space
    calling sprintf"), and a chord may run one from the copy.
    """
    spec = _kittens_copy(root, checkout)
    # The Leader chord's kitten, run from <root>/scripts, finds the copy's Chord spec at ../kittens.
    (root / "scripts").symlink_to(checkout / "scripts")
    return spec


def launcher_copy(root: Path) -> Path:
    """A copy of this checkout's kittens/ in `root`, beside a copy of the Leader chord launcher's code in scripts/, so
    a test may change a launcher source file without touching the checkout; the copy's Chord spec.

    Only the Leader chord's kitten runs from it: a chord that runs another script of scripts/ finds none.
    """
    spec = _kittens_copy(root)
    scripts = root / "scripts"
    scripts.mkdir()
    for name in _LAUNCHER_CODE:
        source = REPO / "scripts" / name
        if source.is_dir():
            shutil.copytree(source, scripts / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(source, scripts / name)
    return spec


def doctor_launcher_copy(root: Path, module: str, name: str, value: object, doctored: object) -> None:
    """The launcher copy in `root` (launcher_copy) with `name: Final = value` in its scripts/leader_chord/`module`
    replaced by `name: Final = doctored`. Raises ValueError when the copy's module does not say `name: Final = value`.
    """
    source = root / "scripts" / "leader_chord" / module
    line = f"\n{name}: Final = {value}\n"
    text = source.read_text()
    if line not in text:
        raise ValueError(f"{source} does not say {line.strip()!r}")
    source.write_text(text.replace(line, f"\n{name}: Final = {doctored}\n"))


def _kittens_copy(root: Path, checkout: Path = REPO) -> Path:
    """A copy of `checkout`'s kittens/ in `root`; its Chord spec."""
    kittens = root / "kittens"
    shutil.copytree(checkout / "kittens", kittens, ignore=shutil.ignore_patterns("__pycache__"))
    return kittens / "which_key_spec.py"


def copy_conf_line(option: str, root: Path) -> str:
    """real_conf_line with its paths into the live config pointing into `root`."""
    return _into_root(real_conf_line(option), root)


def warm_up_conf_line(root: Path) -> str:
    """kitty.conf's line naming the warm-up watcher (the Command palette's and the Leader chord's), its path into the
    live config pointing into `root`: the watcher then imports the Leader chord's kitten from the directory the copy's
    map names it in, so the first press finds the warm-up's build."""
    (line,) = (line for line in real_conf_lines("watcher") if line.endswith(f"/{WARM_UP.name}"))
    return _into_root(line, root)


def counting_builds(spec: Path, log: Path) -> None:
    """End the Chord spec in file `spec` with a line appending one line to `log` each time the launcher loads it to
    build the mode, as CHORD_SPEC_MODULE (leader_chord.chord_code); the navigation reducer's import of it, under
    another name, and the Command palette's load of this checkout's Chord spec add none. builds(log) counts them."""
    with spec.open("a") as out:
        out.write(f"\nif __name__ == {CHORD_SPEC_MODULE!r}:\n")
        out.write(f"    with open({str(log)!r}, 'a') as _built:\n")
        out.write("        _built.write('built\\n')\n")


def builds(log: Path) -> int:
    """How many times the launcher built the mode from a Chord spec counting_builds counts into `log`."""
    return len(log.read_text().splitlines()) if log.exists() else 0


def with_chords(spec: Path, chords: Mapping[str, str]) -> None:
    """End the Chord spec in file `spec` with one more top-level chord per key in `chords`, running its action."""
    with_chord_entries(spec, [{"key": key, "action": action, "desc": action} for key, action in chords.items()])


def with_chord_entries(spec: Path, entries: Iterable[Mapping[str, object]]) -> None:
    """End the Chord spec in file `spec` with `entries`, each one more top-level Chord spec entry, a leaf or a group."""
    with spec.open("a") as out:
        for entry in entries:
            out.write(f"\nSPEC.append({dict(entry)!r})\n")


def with_chord_action(spec: Path, keys: Sequence[str], action: str) -> None:
    """End the Chord spec in file `spec` by giving the chord reached by `keys` the action `action`, keeping every
    prefix on the way and its other chords. Appending an entry instead would replace the whole prefix it is under (a
    key bound twice keeps only its last node)."""
    with spec.open("a") as out:
        out.write('\n_chord = {"children": SPEC}\n')
        out.write(f"for _key in {tuple(keys)!r}:\n")
        out.write('    (_chord,) = [entry for entry in _chord["children"] if entry["key"] == _key]\n')
        out.write(f'_chord["action"] = {action!r}\n')
        out.write("del _chord, _key\n")


def checkout_leader_map(case: TestCase) -> str:
    """kitty.conf's map of the Leader key to the launcher, run from a checkout_copy in a short scratch dir `case`
    removes, its Chord spec's paths into the live config pointing into the copy, whose scripts/ is this checkout's: a
    chord runs this checkout's script, by a short path."""
    root = Path(case.enterContext(tempfile.TemporaryDirectory(prefix="chord-")))
    spec = checkout_copy(root)
    spec.write_text(spec.read_text().replace(f"{SPEC_LIVE_CONFIG}/", f"{root}/"))
    return copy_conf_line(LEADER_MAP, root)


def broken_kitten(directory: Path) -> Path:
    """A kitten in `directory` that raises RuntimeError(BROKEN_ERROR) when kitty runs it; its path."""
    broken = directory / "broken_kitten.py"
    broken.write_text(f"raise RuntimeError({BROKEN_ERROR!r})\n")
    return broken


def window_hooks(kitty: KittyInstance, window_id: int) -> tuple[int, int]:
    """How many focus actions (Window.actions_on_focus_change) and close watchers (Window.watchers.on_close) window
    `window_id` carries, read in kitty's process."""
    focus_actions, close_watchers = cast(
        "list[int]", kitty.kitten_answer(_HOOKS_KITTEN_NAME, _HOOKS_KITTEN, "window hooks", str(window_id))
    )
    return focus_actions, close_watchers


def screen_at_rest(kitty: KittyInstance, window_id: int) -> str:
    """Window `window_id`'s screen text once it held for QUIET_S, its trailing blank lines dropped: the compositor may
    re-tile the private kitty meanwhile, and a program that never redraws on a resize (the private shell, /bin/sh)
    changes only the screen's height."""
    return settled(lambda: kitty.screen_text(window_id).rstrip("\n"), QUIET_S)


def kitty_fds(kitty: KittyInstance) -> list[str]:
    """What each fd kitty's process holds open is (a path, or `socket:`, `pipe:`, `anon_inode:…` with no inode),
    sorted, read in kitty's process."""
    kinds = kitty.kitten_answer(_FDS_KITTEN_NAME, _FDS_KITTEN, "kitty fds")
    assert isinstance(kinds, list), kinds
    return [str(kind) for kind in cast("list[object]", kinds)]


def screen_cells(kitty: KittyInstance, window_id: int) -> list[list[str]]:
    """What kitty holds in each cell of window `window_id`'s screen, row by row, read in kitty's process: a character
    one cell wide reads as itself, the frame's among them, while a cell under a wide character or a grapheme cluster
    reads as kitty 0.51.1's `Line[x]` gives it (`line.c:413-431`: the cluster less its first character, the character
    itself for a plain wide one, '' for a cell after the first), so text is read with `get-text` instead."""
    return cast(
        "list[list[str]]", kitty.kitten_answer(_CELLS_KITTEN_NAME, _CELLS_KITTEN, "screen cells", str(window_id))
    )


def run_probe(kitty: KittyInstance, out: Path, overlay: int, pane: int) -> Probe:
    """The float over `pane` as kitty sees it (float_probe), written to `out`; `overlay` 0 before one opens."""
    out.unlink(missing_ok=True)
    kitty.action("kitten", str(PROBE), str(out), str(overlay), str(pane))
    assert wait_until(out.exists), "the probe kitten never ran"
    return cast("Probe", json.loads(out.read_text()))


def open_stub_float(kitty: KittyInstance, log: Path, *options: str) -> int:
    """STUB floated over kitty's active window by STUB_FLOAT_KITTEN, launched with kitty's launch `options`, logging
    to `log`: the overlay's id once the stub has logged its size."""
    before = kitty.window_ids()
    kitty.action("kitten", str(STUB_FLOAT_KITTEN), *options, sys.executable, str(STUB), str(log))
    overlay = kitty.opened_since(before)
    assert overlay is not None, "the Float host opened no overlay"
    assert wait_until(lambda: log.exists() and "size" in log.read_text()), "the stub never ran"
    return overlay


DEMOTE_KITTEN_NAME: Final = "demote_float.py"
DEMOTE_KITTEN: Final = '''\
"""No-UI kitten for the live tests: demotes the float over a Target window in one call, as a closing float does
(ADR-0008, kitty_float.host.hand_back), or only watches it, logging what kitty does as JSON lines `[kind, payload]`.

  kitten demote_float.py REQUEST

REQUEST is a JSON file (which_key_live.DemoteKittenRequest): `out` (the lines' file), `scripts` (the checkout's
scripts/, where kitty_float is), `overlay` and `target` (window ids), `float_mark` (the tab attribute naming the float,
kitty_float.host.FLOAT_MARK), `demote` (false: only log the first frame with `frame`, or else only watch the float:
kitty's state now, every focus change, and kitty's state as it removes the overlay), `frame` (log how many of the
overlay's magenta pixels the first frame kitty draws next shows) and `action` (a kitty action run against the Target
window after the demotion, or null)."""
import json
import sys


def main(args):
    pass


def log(out, kind, payload):
    with open(out, "a") as lines:
        lines.write(json.dumps([kind, payload]) + "\\n")


def overlay_pixels(pixels):
    """How many RGBA `pixels` are the overlay's magenta (#ff00ff)."""
    return sum(1 for r, g, b in zip(pixels[0::4], pixels[1::4], pixels[2::4]) if r > 200 and g < 60 and b > 200)


def snapshot(boss, mark, tab, overlay, target):
    group = tab.windows.group_for_window(target)
    return {
        "active": boss.active_window.id,
        "group": [window.id for window in group.windows],
        "drawn": [
            window.id for window, visible in tab.windows.iter_windows_with_visibility()
            if visible and window in group.windows
        ],
        "target_visible": target.is_visible_in_layout,
        "overlay_visible": overlay.is_visible_in_layout,
        "float_mark": mark in vars(tab),
        "pane_patched": "set_visible_in_layout" in vars(target),
        "target_size": [target.screen.columns, target.screen.lines],
    }


def hear_focus(boss, out, overlay_id, heard):
    """Log every focus change that reaches a window not yet heard (Window.actions_on_focus_change), and whether the
    overlay was still in kitty's window map then."""
    def changed(window, focused):
        log(out, "focus", {"window": window.id, "focused": focused, "overlay_open": overlay_id in boss.window_id_map})

    for window in boss.window_id_map.values():
        if window.id not in heard:
            heard.add(window.id)
            window.actions_on_focus_change.append(changed)


def float_host_hand_back(scripts):
    """kitty_float.host.hand_back: the copy stub_float_kitten.py loaded, which made the float."""
    sys.path.insert(0, scripts)
    try:
        from kitty_float.host import hand_back
    finally:
        sys.path.remove(scripts)
    return hand_back


def handle_result(args, answer, target_window_id, boss):
    with open(args[1]) as request_file:
        request = json.load(request_file)
    out, mark = request["out"], request["float_mark"]
    overlay, target = boss.window_id_map[request["overlay"]], boss.window_id_map[request["target"]]
    tab = target.tabref()

    def first_frame(os_window_id, window_id, pixels, width, height):
        log(out, "first_frame", overlay_pixels(pixels))

    if not request["demote"] and request["frame"]:
        boss.request_thumbnail(target.os_window_id, first_frame, no_scaling=True)
        return
    hand_back = float_host_hand_back(request["scripts"]) if request["demote"] else None
    heard = set()
    hear_focus(boss, out, overlay.id, heard)
    log(out, "before", snapshot(boss, mark, tab, overlay, target))
    if hand_back is not None:
        hand_back(boss, overlay)
        log(out, "demoted", snapshot(boss, mark, tab, overlay, target))
        if request["frame"]:
            boss.request_thumbnail(target.os_window_id, first_frame, no_scaling=True)
        if request["action"]:
            boss.combine(request["action"], window_for_dispatch=target)
            hear_focus(boss, out, overlay.id, heard)
            log(out, "acted", snapshot(boss, mark, tab, overlay, target))

    def removed(window):
        log(out, "removed", {"active": boss.active_window.id, "float_mark": mark in vars(tab)})

    overlay.actions_on_removal.append(removed)


handle_result.no_ui = True
'''


class Snapshot(TypedDict):
    """kitty's state as DEMOTE_KITTEN reads it in its call."""

    active: int
    """kitty's active window (Boss.active_window): where a key goes."""
    group: list[int]
    """The Target window's window group, bottom to top."""
    drawn: list[int]
    """The windows of that group kitty's layout draws (WindowList.iter_windows_with_visibility)."""
    target_visible: bool
    """The Target window's layout flag (Window.is_visible_in_layout)."""
    overlay_visible: bool
    float_mark: bool
    """Whether the tab carries the float mark (kitty_float.host.FLOAT_MARK)."""
    pane_patched: bool
    """Whether the Float host's patch is on the Target window's set_visible_in_layout."""
    target_size: list[int]
    """The Target window's [columns, lines]."""


class FocusHeard(TypedDict):
    """A focus change that reached a window (Window.actions_on_focus_change)."""

    window: int
    focused: bool
    overlay_open: bool
    """Whether the overlay was still in kitty's window map: False once kitty removes it."""


class Removal(TypedDict):
    """kitty's state as it removes the overlay (Window.actions_on_removal), the window removed from its tab."""

    active: int
    float_mark: bool


@dataclass(frozen=True, slots=True)
class DemoteKittenRequest:
    """What DEMOTE_KITTEN is asked for the float `overlay` over the Target window `target`: demote it (`demote`),
    `action` run in the demoting call; log the first frame kitty draws next (`frame`, alone without `demote`); with
    neither, only watch it."""

    overlay: int
    target: int
    demote: bool = False
    action: str | None = None
    frame: bool = False

    def write(self, scratch: Path, run: int) -> tuple[Path, Path]:
        """This request's file in `scratch`, numbered `run`, and the file the kitten logs to: (log, request)."""
        out, request = scratch / f"demotion-{run}.jsonl", scratch / f"demotion-{run}.json"
        fields = {
            "out": str(out),
            "scripts": str(REPO / "scripts"),
            "overlay": self.overlay,
            "target": self.target,
            "float_mark": FLOAT_MARK,
        }
        request.write_text(json.dumps({**fields, "demote": self.demote, "action": self.action, "frame": self.frame}))
        return out, request


def kitten_lines(case: TestCase, kitty: KittyInstance, out: Path, kinds: Sequence[str]) -> list[str]:
    """DEMOTE_KITTEN's lines in `out` once it has logged each of `kinds` and nothing more for QUIET_S."""

    def complete() -> bool:
        text = out.read_text() if out.exists() else ""
        return all(f'["{kind}"' in text for kind in kinds)

    case.assertTrue(wait_until(complete), f"the kitten never logged all of {kinds}: {kitty.log.read_text()}")
    return settled(out.read_text, QUIET_S).splitlines()


def _kitten_log(lines: Sequence[str]) -> tuple[list[tuple[str, object]], dict[str, object]]:
    """DEMOTE_KITTEN's `lines`, in order and by kind: every kind but `focus` is logged at most once."""
    logged = [cast("tuple[str, object]", tuple(json.loads(line))) for line in lines]
    return logged, dict(logged)


def _watched(
    logged: Sequence[tuple[str, object]], found: Mapping[str, object]
) -> tuple[list[str], Snapshot, list[FocusHeard], Removal]:
    """FloatWatch's fields from DEMOTE_KITTEN's lines (_kitten_log)."""
    return (
        [kind for kind, _ in logged],
        cast("Snapshot", found["before"]),
        [cast("FocusHeard", payload) for kind, payload in logged if kind == "focus"],
        cast("Removal", found["removed"]),
    )


@dataclass(frozen=True, slots=True)
class FloatWatch:
    """What DEMOTE_KITTEN logged watching a float, in order."""

    kinds: list[str]
    """Each line's kind, in the order logged."""
    before: Snapshot
    focus: list[FocusHeard]
    removal: Removal

    @staticmethod
    def read(lines: Sequence[str]) -> FloatWatch:
        return FloatWatch(*_watched(*_kitten_log(lines)))

    def focus_at_removal(self) -> list[FocusHeard]:
        """The focus changes that reached a window once kitty had taken the overlay out of its window map."""
        return [event for event in self.focus if not event["overlay_open"]]


@dataclass(frozen=True, slots=True)
class Demotion(FloatWatch):
    """What DEMOTE_KITTEN logged demoting a float, in order."""

    demoted: Snapshot
    """Just after the demotion, in the same call."""
    acted: Snapshot | None
    """Just after the action run in the demoting call; None without one."""
    first_frame: int | None
    """The overlay's magenta pixels in the first frame kitty drew after the demotion; None unless asked for."""

    @staticmethod
    def read(lines: Sequence[str]) -> Demotion:
        logged, found = _kitten_log(lines)
        return Demotion(
            *_watched(logged, found),
            cast("Snapshot", found["demoted"]),
            cast("Snapshot | None", found.get("acted")),
            cast("int | None", found.get("first_frame")),
        )

    def focus_in_the_demoting_call(self) -> list[tuple[int, bool]]:
        """The focus changes heard between the snapshots before and just after the demotion: (window, focused)."""
        start, end = self.kinds.index("before"), self.kinds.index("demoted")
        first = self.kinds[:start].count("focus")
        heard = self.focus[first : first + self.kinds[start:end].count("focus")]
        return [(event["window"], event["focused"]) for event in heard]


def largest_box_of(probe: Probe) -> BoxSize:
    """The largest box the float host offers in the probed tab area."""
    return largest_box(Rect(*probe["area"]), CellSize(*probe["cell"]), MARGIN_CELLS)


def bottom_right_box(probe: Probe, size: BoxSize) -> list[int]:
    """The pixel rect, as the probe reports a box, of a box of `size` at the bottom right of the probed tab area
    inside the float host's margin."""
    area, (cell_width, cell_height) = Rect(*probe["area"]), probe["cell"]
    right, bottom = area.right - MARGIN_CELLS * cell_width, area.bottom - MARGIN_CELLS * cell_height
    return [right - size.columns * cell_width, bottom - size.lines * cell_height, right, bottom]


def error_window(kitty: KittyInstance, before: Set[int], timeout_s: float = 8.0) -> tuple[int, str]:
    """kitty's error window, the window opened since the windows `before` that is drawn whole (its last line, "Press
    Enter or Esc to exit" or "Press e to see detailed traceback", shows) within `timeout_s`, beside any other window
    opened meanwhile (the popup's, which may close meanwhile): its id, and what it holds, its scrollback too, so a
    short window that scrolled its title off still names it, its whitespace joined."""

    def drawn() -> tuple[int, str] | None:
        for window_id in kitty.window_ids() - before:
            with suppress(RemoteControlError):  # a window removed meanwhile, such as the popup's
                text = kitty.window_text(window_id)
                if "Press " in text:
                    return window_id, " ".join(text.split())
        return None

    found = poll(drawn, timeout_s)
    assert found is not None, f"no error window drew whole; kitty's log:\n{kitty.log.read_text()}"
    return found


def reporting(directory: Path) -> str:
    """A shell command that reports `directory` to kitty as the shell's (OSC 7), as a shell with kitty's shell
    integration does at each prompt."""
    return f"printf '\\033]7;file://localhost{directory}\\033\\\\'"


_LOOKUPS_KITTEN_NAME: Final = "directory_lookups.py"
_LOOKUPS_KITTEN: Final = '''\
"""No-UI kitten for the live tests (which_key_live.directory_lookups): writes as JSON how many /proc scans kitty has
made (kitty.child.process_group_map, behind its lookup of a window's directory) while launching a window
(kitty.launch.launch) since this kitten first ran, counting from then on."""
import json
import os

import kitty.child as child
import kitty.launch as launch


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    scan = child.process_group_map
    if not hasattr(scan, "scans"):
        launch_window = launch.launch
        launching = [0]

        def counted_scan():
            counted_scan.scans += launching[0] > 0
            return scan()

        def counted_launch(*args, **kwargs):
            launching[0] += 1
            try:
                return launch_window(*args, **kwargs)
            finally:
                launching[0] -= 1

        counted_scan.scans = 0
        child.process_group_map, launch.launch = counted_scan, counted_launch
    with open(args[1] + ".new", "w") as out:
        json.dump(child.process_group_map.scans, out)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
'''


def directory_lookups(kitty: KittyInstance) -> int:
    """How many /proc scans kitty has made inside a window's launch, as it looks up the directory `--cwd=current` asks
    for, since the first call of this, which starts counting and answers 0; counted in kitty's process (the float host
    looks kitty's launch up afresh on every open, and kitty's process cache calls the scan by its module name)."""
    scans = kitty.kitten_answer(_LOOKUPS_KITTEN_NAME, _LOOKUPS_KITTEN, "directory lookups")
    assert isinstance(scans, int), scans
    return scans


_SGR: Final = re.compile(r"\x1b\[([0-9;:]*)m")
"""An SGR sequence and its parameters, the one escape sequence get-text --ansi writes on a screen of text."""


@dataclass(frozen=True)
class Pen:
    """The attributes a cell stores, as kitty's SGR states them; colours as `5` (a palette slot) or `2:r:g:b`."""

    bold: bool = False
    dim: bool = False
    italic: bool = False
    reverse: bool = False
    strikethrough: bool = False
    underline: int = 0
    foreground: str = ""
    background: str = ""
    underline_colour: str = ""


@dataclass(frozen=True)
class StyledCell:
    """A character on screen and the pen it is drawn in."""

    text: str
    pen: Pen


_FIXED: Final[dict[int, dict[str, bool | int | str]]] = {
    1: {"bold": True},
    2: {"dim": True},
    3: {"italic": True},
    7: {"reverse": True},
    9: {"strikethrough": True},
    22: {"bold": False, "dim": False},
    23: {"italic": False},
    24: {"underline": 0},
    27: {"reverse": False},
    29: {"strikethrough": False},
    39: {"foreground": ""},
    49: {"background": ""},
    59: {"underline_colour": ""},
}
"""The SGR parameters that set fields to fixed values, and what they set."""


def _colour(code: int, rest: Iterator[str]) -> str:
    """The colour SGR `code` (30-37, 90-97, 40-47, 100-107, or 38, 48 and 58 with what `rest` holds after them) names."""
    if code in (38, 48, 58):
        kind = next(rest)
        if kind == "5":
            return str(int(next(rest)))
        if kind == "2":
            return "2:" + ":".join(str(int(next(rest))) for _ in range(3))
        raise AssertionError(f"a colour kitty does not write: {code}:{kind}")
    base = code % 10
    return str(base + 8 if code >= 90 else base)


def _colour_field(code: int) -> str:
    """The field the colour SGR parameter `code` sets."""
    if 30 <= code <= 38 or 90 <= code <= 97:
        return "foreground"
    if 40 <= code <= 48 or 100 <= code <= 107:
        return "background"
    if code == 58:
        return "underline_colour"
    raise AssertionError(f"an SGR parameter kitty's get-text does not write: {code}")


def _after_sgr(pen: Pen, parameters: str) -> Pen:
    """`pen` after an SGR of `parameters`: `;`-separated, each with its `:` subparameters; an empty one is 0."""
    parameter_list = iter(parameters.split(";") if parameters else ["0"])
    for parameter in parameter_list:
        code, *subparameters = parameter.split(":")
        pen = _after_code(pen, int(code or "0"), subparameters, parameter_list)
    return pen


def _after_code(pen: Pen, code: int, subparameters: list[str], following: Iterator[str]) -> Pen:
    """`pen` after the SGR parameter `code` with its `subparameters`; a colour written without them takes its slot or
    components from the parameters `following` it."""
    if code == 0:
        return Pen()
    if (changes := _FIXED.get(code)) is not None:
        return replace(pen, **changes)
    if code == 4:
        return replace(pen, underline=int(subparameters[0]) if subparameters else 1)
    rest = iter(subparameters) if subparameters else following
    return replace(pen, **{_colour_field(code): _colour(code, rest)})


def styled_cells(kitty: KittyInstance, window_id: int) -> list[list[StyledCell]]:
    """Window `window_id`'s screen as kitty's get-text --ansi gives it, as cells: each line's characters with the pen
    each is drawn in, read off kitty's own SGR for the attributes a cell stores (`kitty/line.c`, `cell_as_sgr`). Each
    line starts in the default pen (kitty starts each with SGR 0)."""
    rows: list[list[StyledCell]] = []
    for line in kitty.screen_text(window_id, ansi=True).splitlines():
        pen = Pen()
        row: list[StyledCell] = []
        at = 0
        for found in _SGR.finditer(line):
            row.extend(StyledCell(character, pen) for character in line[at : found.start()])
            pen = _after_sgr(pen, found.group(1))
            at = found.end()
        row.extend(StyledCell(character, pen) for character in line[at:])
        rows.append(row)
    return rows


def pens_of(rows: Sequence[Sequence[StyledCell]], text: str) -> list[Pen]:
    """The pens of the first cells on a line of `rows` that show `text`."""
    for row in rows:
        shown = "".join(cell.text for cell in row)
        if (at := shown.find(text)) >= 0:
            return [cell.pen for cell in row[at : at + len(text)]]
    raise AssertionError(f"{text!r} is not on screen: {[''.join(cell.text for cell in row) for row in rows]}")


LEADER: Final = KeyPress(ord(" "), mods=CTRL)
"""ctrl+space, the key LEADER_MAP maps: the Leader key, as every live test of the launcher and the bench press it."""
LEADER_MAP: Final = f"map {LEADER_KEY}"
"""kitty.conf's map of the Leader key to the launcher, as real_conf_line finds it."""
PREFIX: Final = KeyPress.typing("u")
"""The test prefix."""
ALIAS: Final = "leader_chord_test_alias"
RECORDER: Final = Path(__file__).with_name("key_recorder.py")
LEAF_KITTEN: Final = """\
def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    with open({log!r}, "a") as log:
        log.write(f"{{args[1]}} {{target_window_id}}\\n")


handle_result.no_ui = True
"""
"""A test chord's leaf: logs its argument and the window kitty ran it against."""
POPUP_S: Final = 5.0
"""How long the popup may take to open and draw once the wait ends."""
GUTTER: Final = " │ "
"""Between two columns of the popup's box."""
SEPARATOR: Final = "  →  "
"""Between a row's key and its description."""
FRAME_COLUMNS: Final = 4
"""The frame's share of a line of the box: `│ ` before the content and ` │` after it."""
SMALLER_FONTS: Final = ("8", "7", "6", "5", "4")
LARGER_FONTS: Final = ("16", "20", "24", "28", "32", "40", "48")


def one_tab_and_no_workspace(_target_window_id: int) -> NumberedCounts:
    """The live counts of a private kitty as it starts."""
    return NumberedCounts(1, 0)


def column_major(body: Sequence[str]) -> list[str]:
    """The non-blank cells of a box's content lines read column by column, each a header, a row's key cell or `…`."""
    columns: list[list[str]] = []
    for line in body:
        for index, cell in enumerate(line.split(GUTTER)):
            if index == len(columns):
                columns.append([])
            columns[index].append(cell.split("→")[0].strip())
    return [cell for column in columns for cell in column if cell]


def skip_unless_built(case: TestCase, binary: Path) -> None:
    """Skip `case` while `binary`, a release build of this checkout, is not built."""
    if not os.access(binary, os.X_OK):
        case.skipTest(f"{binary} is not built: run `{WHICH_KEY_BUILD_COMMAND}`")


def keys_then_a_and_b(case: TestCase, kitty: KittyInstance, keys: Sequence[Step], closing: int) -> KeysHandled:
    """`keys` handed to kitty with the float `closing` open, then `a` in the last key's own turn and `b` on the next
    turn of kitty's main loop (NEXT_TURN), both before kitty removed `closing`: what handing them to kitty did."""
    handled = kitty.handle_keys([*keys, KeyPress.typing("a"), NEXT_TURN, KeyPress.typing("b")])
    pressed = sum(isinstance(step, KeyPress) for step in keys)  # KeysHandled.windows counts presses only
    case.assertIn(closing, handled.windows[pressed], "kitty removed the float before the key in the same turn")
    case.assertIn(closing, handled.windows[pressed + 1], "kitty removed the float before the key on the next turn")
    return handled


def assert_a_and_b_typed(case: TestCase, kitty: KittyInstance, picker: int) -> None:
    """The Picker `picker`'s query line shows `ab`, what keys_then_a_and_b typed. The query line, not any line holding
    the keys: a row can hold them untyped (the Workspace picker's "open · 1 tab")."""
    case.assertIsNotNone(poll(lambda: shows(kitty, picker, "› ab")), kitty.screen_text(picker))


def window_showing(case: TestCase, kitty: KittyInstance, windows: Set[int], title: str) -> int:
    """The window `kitty` opened since `windows` (the popup, a Picker), once its top edge shows `title`."""
    opened = kitty.opened_since(windows, timeout_s=POPUP_S)
    assert opened is not None, f"no window opened; kitty's log:\n{kitty.log.read_text()}"
    case.assertTrue(poll(lambda: shows(kitty, opened, title), POPUP_S), kitty.log.read_text())
    return opened


class LivePanesTestCase(LiveKittyTestCase):
    """A private kitty and a scratch directory, set by the subclass's setUp: panes opened and focused in it, and skips
    for a binary that is not there."""

    kitty: KittyInstance
    scratch: Path

    def split(self, *program: str) -> int:
        """A second pane running `program` (default the shell), focused; its window id."""
        before = self.kitty.window_ids()
        self.kitty.action("launch", "--location=vsplit", *program)
        pane = self.kitty.opened_since(before)
        assert pane is not None, "the second pane never opened"
        self.focus(pane)
        return pane

    def focus(self, window_id: int) -> None:
        self.kitty.focus_window(window_id)
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == window_id), self.kitty.ls())

    def recorder_pane(self) -> tuple[int, Path]:
        """A second pane running the key recorder, focused: its window id, and the file its received bytes go to."""
        received = self.scratch / "received"
        target = self.split(sys.executable, str(RECORDER), str(received))
        self.assertTrue(wait_until(received.exists), "the key recorder never started")
        return target, received

    def skip_without_the_pickers_binary(self) -> None:
        if not os.access(BINARY, os.X_OK):
            self.skipTest(f"{BINARY} is not installed")


@skip_unless_live("WHICH_KEY_LIVE")
class LiveLeaderChordTestCase(LivePanesTestCase):
    kitty_class: ClassVar[type[KittyInstance]] = KittyInstance
    """The private kitty's kind."""
    which_key: ClassVar[Path | None] = None
    """The Which-key popup's binary the private kitty finds; None for none, so the first chord still pending on the
    turn after the press ends with kitty's error window naming it, in each private kitty. A test whose chord stays
    pending past the press's own turn without meaning to see that error links a build (WHICH_KEY_BUILD)."""

    def setUp(self) -> None:
        if self.which_key is not None:
            skip_unless_built(self, self.which_key)
        installed = tuple(binary for binary in (BINARY,) if os.access(binary, os.X_OK))
        self.home = private_session_home(self, (*installed, *(() if self.which_key is None else (self.which_key,))))
        # Short: a chord may run a UI kitten from the copy (checkout_copy).
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="chord-")))
        self.leaves_log = self.scratch / "leaves.log"
        self.leaf = self.scratch / "leaf_kitten.py"
        self.leaf.write_text(LEAF_KITTEN.format(log=str(self.leaves_log)))
        broken = broken_kitten(self.scratch)
        chords = {
            "z": f"kitten {self.leaf} z",
            "y": f"kitten {self.leaf} y",
            "e": ALIAS,
            "i": f"kitten {broken}",
            "q": "bogus_action",
        }
        self.spec = self.copy(self.scratch)
        with_chords(self.spec, chords)
        below = [
            {"key": "shift+e", "action": f"kitten {self.leaf} below", "desc": "below"},
            # bound at the root too (a split, scrollback in nvim): below `u` they run their own leaves
            {"key": "bar", "action": f"kitten {self.leaf} bar_below", "desc": "bar below"},
            {"key": "slash", "action": f"kitten {self.leaf} slash_below", "desc": "slash below"},
        ]
        with_chord_entries(self.spec, [{"key": "u", "group": "+test", "children": below}])
        # The real `g o` opens the Workspace picker, a window and a process: only its action is swapped for the
        # logging leaf, keeping the real `g` prefix, so that what `g o` shows is the launcher's path.
        with_chord_action(self.spec, ("g", "o"), f"kitten {self.leaf} g_o")
        conf = (
            copy_conf_line(LEADER_MAP, self.scratch),
            f"action_alias {ALIAS} kitten {self.leaf} alias",
            *self.more_conf(),
        )
        self.kitty = self.enterContext(self.kitty_class.private(conf, prefix="leader-chord-live-"))

    def more_conf(self) -> tuple[str, ...]:
        """More kitty.conf lines for the private kitty, its paths into the live config pointing into `self.scratch`."""
        return ()

    def keep_only(self, rows: str) -> None:
        """End the Chord spec copy keeping only the entries the expression `rows` lists: the next press reloads it."""
        with self.spec.open("a") as spec:
            spec.write(f"\nSPEC[:] = {rows}\n")

    def reload_kitty_conf(self, old: str, new: str) -> None:
        """kitty.conf's `old` replaced by `new`, and kitty.conf read again (`load_config_file`)."""
        self.edit_kitty_conf(old, new)
        self.kitty.action("load_config_file")

    def edit_kitty_conf(self, old: str, new: str) -> None:
        """kitty.conf's `old` replaced by `new`, not yet read by kitty."""
        conf = self.kitty.config_dir / "kitty.conf"
        text = conf.read_text()
        self.assertIn(old, text)
        conf.write_text(text.replace(old, new))

    def copy(self, root: Path) -> Path:
        """The checkout copy the private kitty runs from, in `root`; its Chord spec."""
        return checkout_copy(root)

    def leaves(self) -> list[tuple[str, int]]:
        """The test chords' leaves that ran, in order, each with the id of the window it ran against."""
        if not self.leaves_log.exists():
            return []
        return [
            (key, int(window)) for key, window in (line.split() for line in self.leaves_log.read_text().splitlines())
        ]

    def popup_after(self, presses: Sequence[Step], title: str) -> tuple[int, KeysHandled]:
        """`presses`, handed to kitty in one turn of its main loop: the popup's window, opened on a later turn, once
        its top edge shows `title`, and what handing the presses to kitty did."""
        windows = self.kitty.window_ids()

        handled = self.kitty.handle_keys(presses)

        self.assertEqual(handled.started, frozenset(), "nothing starts in the keys' own turn")
        return window_showing(self, self.kitty, windows, title), handled

    def assertFloatsOver(self, overlay: int, target: int, what: str) -> Probe:
        """The float over `target` as kitty sees it (run_probe), once that shows `overlay`, `what` (the Picker, the
        popup), floating over `target` with the float host's patches, and `target` still drawn under it."""
        probe = run_probe(self.kitty, self.scratch / "float.json", overlay, target)
        self.assertEqual(
            probe["patched"], ["pane.set_visible_in_layout", f"tab.{FLOAT_MARK}"], f"{what} floats over the target"
        )
        self.assertTrue(probe["pane_visible"], f"the Target window shows under {what}")
        return probe

    def palette_over_recorder(self) -> tuple[int, Path, int]:
        """The key recorder's pane, focused, the Target window; the file its received bytes go to; and the Command
        palette over it (open_picker)."""
        target, received = self.recorder_pane()
        return target, received, open_picker(self, self.kitty, "commands")

    def close(self, popup: int) -> None:
        """Esc, once the popup is gone and no kitty-which-key runs."""
        self.kitty.dispatch_keys([ESCAPE])
        self.assertPopupGone(popup)

    def error_window_after(self, *presses: Step) -> str:
        """What kitty's error window shows once `presses` are typed."""
        before = self.kitty.window_ids()
        self.kitty.dispatch_keys(presses)
        return error_window(self.kitty, before)[1]

    def close_error_window(self, error: int) -> None:
        self.kitty.press("enter", error)
        self.assertTrue(wait_until(lambda: error not in self.kitty.window_ids()), "the error window stayed open")

    def two_panes(self) -> tuple[int, int]:
        """The first pane, focused, and a second beside it (`split`)."""
        (left,) = self.kitty.window_ids()
        right = self.split()
        self.focus(left)
        return left, right

    def target_beside_recorder(self) -> tuple[int, int, Path]:
        """The first window, focused, the Target window; the key recorder's pane beside it; the file its received
        bytes go to."""
        (target,) = self.kitty.window_ids()
        recorder, received = self.recorder_pane()
        self.focus(target)
        return target, recorder, received

    def assertEndedAndKeyReached(self, received: Path, windows: set[int], key: bytes = b"z") -> None:
        """No leaf run, `key` at the newly focused program, kitty's windows `windows`, kitty's log clean."""
        self.assertEqual(self.leaves(), [])
        self.assertEqual(settled(received.read_bytes, QUIET_S), key)
        self.assertEqual(self.kitty.window_ids(), windows)
        self.assertLogClean(self.kitty)

    def assertKeysTypedInItsTurnAndTheNextReach(self, keys: Sequence[KeyPress], closing: int, received: Path) -> None:
        """`keys` typed with the float `closing` open, ending the chord, then `a` in the last key's own turn and `b`
        on the next turn (keys_then_a_and_b): both reach the key recorder, whose received bytes go to `received`; none
        is lost to the dying float."""
        _ = keys_then_a_and_b(self, self.kitty, keys, closing)

        self.assertEqual(settled(received.read_bytes, QUIET_S), b"ab")

    def open_popup(self) -> int:
        """The Leader key: the popup's window, once it shows the root level."""
        popup, _handled = self.popup_after([HELD, FOCUSED, LEADER], "╭─ which-key ")
        return popup

    def open_prefix_popup(self) -> int:
        """The Leader key, then `u` in its turn: the popup's window, once it shows the prefix's level."""
        popup, _handled = self.popup_after([HELD, FOCUSED, LEADER, PREFIX], "╭─ which-key u ")
        return popup

    def assertPopupGone(self, popup: int) -> None:
        self.assertTrue(wait_until(lambda: popup not in self.kitty.window_ids(), POPUP_S), "the popup stayed open")
        self.assertTrue(wait_until(lambda: running(WHICH_KEY_BUILD) == [], POPUP_S), "kitty-which-key still runs")

    def assertPaletteRemoved(self, palette: int) -> None:
        """kitty removes the Command palette's window `palette`."""
        self.assertTrue(wait_until(lambda: palette not in self.kitty.window_ids()), "the palette stayed open")

    def assertPaletteClosesItsTargetWindow(self, palette: int, other: int) -> None:
        """The Command palette `palette` shows, and its close window closes its Target window, not the pane `other`;
        no mode was left on kitty's stack: `y` chorded then runs against `other`."""
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, COMMAND_PALETTE)), self.kitty.screen_text(palette))
        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, palette, "› close window")), self.kitty.screen_text(palette)
        )
        self.kitty.press("enter", palette)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {other}), self.kitty.window_ids())
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("y")])
        self.assertEqual(self.leaves(), [("y", other)])

    def assertIgnoredAndChordStillPending(self, *presses: KeyPress) -> None:
        """`presses` typed mid-chord reach no program and leave the chord pending: the leaf typed next runs, and
        only the key after it reaches the program."""
        target, received = self.recorder_pane()
        windows = self.kitty.window_ids()

        started = self.kitty.dispatch_keys([LEADER, *presses, KeyPress.typing("z"), KeyPress.typing("x")])

        self.assertEqual(self.leaves(), [("z", target)])
        self.assertEqual(settled(received.read_bytes, QUIET_S), b"x")
        self.assertEqual(started, frozenset())
        self.assertEqual(self.kitty.window_ids(), windows)
        self.assertLogClean(self.kitty)

    def assertLeafRunsAgainstTheFocusedWindow(self, leaf: str, *presses: KeyPress) -> None:
        """The chord `presses` runs `leaf` against the focused window of two, with no window opened and no process
        started."""
        first, _second = self.two_panes()
        windows = self.kitty.window_ids()

        started = self.kitty.dispatch_keys([LEADER, *presses])

        self.assertEqual(self.leaves(), [(leaf, first)])
        self.assertEqual(started, frozenset())
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), windows)
        self.assertLogClean(self.kitty)


class PopupTestCase(LiveLeaderChordTestCase):
    """The Which-key popup, its binary this checkout's release build, in a private kitty asking for 100x40 cells: the
    root level's second section header needs the box to reach past the first section."""

    which_key = WHICH_KEY_BUILD

    def setUp(self) -> None:
        super().setUp()
        # kitty starts at the size it asks for and lays its panes out at the compositor's only after its resize
        # debounce: sizes taken before that are not the ones the popup opens over.
        self.kitty.settle()

    def more_conf(self) -> tuple[str, ...]:
        return ("remember_window_size no", "initial_window_width 100c", "initial_window_height 40c")

    def asked_box(self, popup: int) -> BoxSize | None:
        """The box the popup asks the float host for; None before it asks."""
        window = self.kitty.window(popup)
        return None if window is None else parse(window["user_vars"].get(BOX_VAR, ""))

    def boxed(self, popup: int) -> list[str]:
        """The popup's screen once it has asked for its box and shows a whole framed box as large as its window, as it
        stays for QUIET_S."""

        def framed() -> list[str] | None:
            screen = screen_text_lines(self.kitty, popup)
            if screen is None or len(screen) < 2 or self.asked_box(popup) is None:
                return None
            columns, lines = self.kitty.size(popup)
            top, *body, edge = screen
            whole = (
                len(screen) == lines
                and top.startswith("╭")
                and edge == "╰" + "─" * (columns - 2) + "╯"
                and all(line.startswith("│ ") and line.endswith(" │") and cell_width(line) == columns for line in body)
            )
            return screen if whole else None

        self.assertIsNotNone(poll(framed, POPUP_S), f"the popup never showed a whole box: {self.kitty.ls()}")
        screen = settled(framed, QUIET_S)
        assert screen is not None, "the popup's box changed and was not whole"
        return screen

    def root_sections(self) -> list[Section]:
        """The root level's sections that hold rows, in the order the launcher sends them."""
        chords = ChordSpecFile(self.spec, "popup_test", str, str, LEADER_KEY, one_tab_and_no_workspace).load()
        any_target = 0  # one_tab_and_no_workspace answers alike for every Target window
        return [section for section in chords.level(any_target, (), chords.trie).sections if section.rows]

    def redrawn(self, popup: int, title: str, *keys: KeyPress) -> list[str]:
        """`keys` typed with the popup showing: the popup's screen once its top edge starts with `title`."""
        self.assertEqual(self.kitty.dispatch_keys(keys), frozenset(), "no second popup")

        def redrawn_screen() -> list[str] | None:
            lines = screen_text_lines(self.kitty, popup)
            return lines if lines and lines[0].startswith(title) else None

        lines = poll(redrawn_screen, POPUP_S)
        assert lines is not None, f"never redrawn to {title!r}: {self.kitty.screen_text(popup)}"
        return lines

    def probe(self, overlay: int, pane: int) -> Probe:
        """The float over `pane` as kitty sees it (float_probe); `overlay` 0 for none."""
        return run_probe(self.kitty, self.scratch / "probe.json", overlay, pane)

    def assertAtTheBottomRightOfTheTabArea(self, popup: int, pane: int) -> None:
        """The popup over `pane` shows as a box as large as its window, at the bottom right of the tab area inside the
        float host's margin."""
        probe = self.probe(popup, pane)
        overlay = probe["overlay"]
        assert overlay is not None and overlay["box"] is not None, f"no box: {probe}"
        self.assertEqual(overlay["box"], bottom_right_box(probe, BoxSize(*overlay["screen"])))
        self.assertTrue(probe["pane_visible"], "the pane under the popup still shows")

    def largest_box(self, pane: int) -> BoxSize:
        """The largest box the float host offers over `pane` now."""
        return largest_box_of(self.probe(0, pane))

    def font(self, size: str) -> None:
        """Every OS window's font at `size` points (`0`: kitty.conf's), once kitty has laid its windows out again."""
        self.kitty.action("change_font_size", "all", size)
        self.kitty.settle()

    def font_where(self, pane: int, sizes: Sequence[str], fits: Callable[[BoxSize], bool]) -> BoxSize:
        """The first font size of `sizes` at which the largest box over `pane` `fits`, set; that box.

        Raises RuntimeError naming the compositor's tile when none does.
        """
        for size in sizes:
            self.font(size)
            area = self.largest_box(pane)
            if fits(area):
                return area
        raise RuntimeError(f"no font size in {sizes} fits the test in the tile the compositor gave: {self.kitty.ls()}")

    def root_widths(self) -> tuple[int, int, int]:
        """The root level's widest key cell, the widest row the popup draws (`key  →  desc`), and the row its first
        section shows first (plain rows before group rows), the one row every box too narrow for two columns shows,
        however few lines the compositor leaves it."""
        sections = self.root_sections()
        rows = [row for section in sections for row in section.rows]
        key = max(cell_width(row.key) + row.group for row in rows)

        def widest(rows: Sequence[Row]) -> int:
            return key + cell_width(SEPARATOR) + max(cell_width(row.desc) for row in rows)

        return key, widest(rows), widest([min(sections[0].rows, key=lambda row: row.group)])

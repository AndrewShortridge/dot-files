"""Latency of the Leader chord, press to its action, in a private kitty: the launcher's path (the mode kitty reads the
chord's keys in), with the PRD's budgets (`.scratch/which-key-rust/PRD.md`) printed met or missed.

Kinds, one run of each per round in an order shuffled from a fixed seed, after one discarded cold run of each (cold
caches, first imports; printed to stderr):

- `launcher fast`: ctrl+space (this checkout's map, run against a copy of its kittens/), then `z`, handed to kitty's
  own key dispatch in kitty's process, one after the other with no pause (KittyInstance.handle_keys): a fast chord as
  kitty receives one typed at once, so kitty's matching of the mode's keys is part of what is timed.
- `launcher slow`: ctrl+space alone, handed to kitty's key dispatch the same way, then no key for SLOW_PAUSE: the wait
  ends and the Which-key popup (this checkout's release build of kitty-which-key, linked into the private kitty's
  home) draws its first frame; Esc, handed to kitty's key dispatch from kitty's timer, then ends the chord, and the
  next run waits for the popup to be gone.
- `launcher leaf`: ctrl+space alone, then no key for SLOW_PAUSE, so the popup shows, then `z` handed to kitty's key
  dispatch in a call of its own: a leaf pressed with the popup showing. The run fails when the popup's first frame was
  not written before `z` was pressed.
- `launcher switch`: the Command palette opened over the Target window (untraced), then F9, the Window picker's key
  map (`kitten <copy>/scripts/picker_kitten.py windows`), handed to kitty's key dispatch in a call of its own, then
  no key for SLOW_PAUSE and Esc, which closes the Window picker: a Picker's key pressed in another Picker. It needs
  the Pickers' binary installed (pickers.launcher.BINARY), linked into the private kitty's home.

`z` is a root leaf the copy's Chord spec gains: a no-UI kitten that stamps, in kitty's process, both clocks.

The fast runs, ms, on kitty's monotonic clock, every stamp taken in kitty's process:

- press: just before kitty is handed ctrl+space;
- ran: the leaf's action running;
- press_key: kitty's main thread dispatching ctrl+space, the launcher's press included (kitty building its no-UI
  kitten, the launcher loading the Chord spec and pushing the mode);
- z_key_with_leaf: kitty's main thread dispatching `z`, which runs the leaf inside its dispatch;
- leaf: the leaf's action alone, `boss.combine` of it against the active window as the launcher runs a root leaf,
  timed right after the chord;
- z_key: z_key_with_leaf less leaf, the launcher's share of `z`.

Releases (hundredths of a ms each) count in ran, not in the per-key figures.

The slow runs, ms, from the chord's trace line (leader_chord.trace), every stamp on CLOCK_MONOTONIC in kitty's process
or the binary's, read from the line once the chord has ended (nothing is asked of kitty while the popup opens);
popup_run says what each is. first_frame_written is the press to the first frame written (stamped by the binary as it
hands its frame to its terminal); wait_to_frame is the wait ending to the first frame written, the span the
first-frame budget bounds; the rows after them break it down by the line's stamps.

The leaf runs, ms (leaf_run): leaf_ran, `z` pressed to the leaf's action running (the stamp is polled for: a launcher
that runs the action only once kitty has removed the popup's overlay stamps it later), and leaf_key, kitty's main
thread dispatching `z`, the action included when it runs inside.

The switch runs, ms (switch_run), from the Window picker's trace line (crates/picker/src/trace.rs, the line its binary
appends as it closes): switch_to_frame, F9 pressed to the Window picker's first frame written; switch_asked, F9
pressed to the Pickers' launcher asking kitty for its overlay; switch_key, kitty's main thread dispatching F9, the
open included when it runs inside.

The slow, leaf and switch runs are the only ones traced: a no-UI kitten turns the trace's switch on in kitty's process
just before each and off right after it, so the fast runs run with the trace off.

Budgets (the PRD's Budgets: medians, warm), printed after the table:

- fast chord: ran within 10 ms of the press;
- kitty's main thread per chord key, the launcher's handler: at most 1 ms for press_key and for z_key alike;
- the Which-key popup's first frame: wait_to_frame within 16 ms of the wait ending (the main loop's turn after the
  press, the wait being 0), printed with its spread and how many rounds were over, since kitty's open varies from one
  session to the next.

Then, for each leaf kind, its leaf_ran and in how many rounds its action ran inside `z`'s own dispatch: leaf_ran at
most leaf_key, a round counting only when it surely did, since `z`'s press is stamped just before kitty is handed it;
and for each switch kind, its switch_to_frame and in how many rounds the Window picker's overlay was asked for inside
F9's own dispatch, by the same rule (switch_asked at most switch_key).

With --against DIR, the session also benches DIR's launcher: DIR is an older tree of this repo (`git archive <commit>`
into a directory named after the commit, which labels its kinds). Its kinds run in a second private kitty, from a copy
of DIR's kittens/ beside a link to DIR's scripts/, with this tree's harness (keys, stamps, trace parse, figures), so
only the launcher differs. Both kitties stay open for the whole session and the eight kinds share each round's
shuffled order, so a drift in the machine's load falls on both trees alike; wait_late_at_least takes each tree's own
WAIT_S. After the leaf and switch lines, this tree against DIR (against_lines): the fast chord, the press to the first
frame, the leaf and the switch, each this tree's median against DIR's spread, within it while at most DIR's p90 (the
rule the start-up session's warm spread uses).

The launcher's path needs no focus (kitty is handed the keys for its OS window by id), but its slow run keeps a chord
pending, which ends when its Target window loses focus: once at the start kitty drops the compositor's focus callbacks
and is told its OS window has focus (which_key_live.HELD, FOCUSED), as the live tests that keep a chord pending do; a
run that fails (a slow run whose line lacks the popup's first frame, say) is repeated, at most RUN_ATTEMPTS attempts
in all, printing each failed attempt and why. A round with a run whose every attempt failed is discarded whole, named
in the output and made up by a further round, at most MAX_FAILED_ROUNDS of them; past that, or when kitty stalls,
goes or refuses a remote-control call, the bench prints the rounds it completed marked INCOMPLETE, with the reason, and
exits 1. A failed run is never in the figures. The private kitty has one tab and no tab bar, so pushing and popping
the mode redraws less than in the Main kitty. Its Target window is /bin/sh at a prompt, which reports no directory;
with --target-reports-its-directory the shell first reports one (OSC 7) and runs a program (sleep), as a pane of the
Main kitty's shell with kitty's shell integration running a program does. The load and the other kitty processes are
printed at the start and the end, so a contaminated run shows in its own output.

The bench refuses to start while WHICH_KEY_BUILD is not built or is older than any source file cargo's dep-info beside
it lists, naming the command that builds it.

With --starts, the bench runs the start-up session instead: the first press after kitty starts, with and without the
Leader chord's warm-up. Each run starts a private kitty afresh, from one checkout copy whose Chord spec counts the
launcher's builds (which_key_live.counting_builds), runs a fast chord as `launcher fast` does (the first press), then
WARM_PRESSES more (the warm press, in the same kitty), then one after `load_config_file` (the first press after a
config reload, which builds the mode again). Kinds, one start of each per round in an order shuffled from the same seed,
after one discarded cold start of each:

- `with the warm-up`: the copy's picker_warmup_watcher, as kitty.conf names it beside the map, so the warm-up builds
  the mode the first press pushes; the first press waits for that build (at most WARM_UP_S);
- `without the warm-up`: a watcher running the Command palette's warm-up alone (PICKERS_WARM_UP_WATCHER), as kitty
  started before the Leader chord warmed up too;
- with --against DIR, a kind labelled DIR's name: DIR's launcher with DIR's own watcher (kitty.conf's line pointing
  into DIR's copy), the first press waiting for no build.

Each run's builds before the first press, at it and at the press after the reload are printed with the times, so a
tree whose watcher does not warm the Leader chord up shows it. After the table, for each kind: the first press's median
against the warm press's spread (every warm chord of every start of that kind), within it while the median is at most
its p90, and the first press after a config reload. No popup opens (each chord is typed in one turn), so the session
needs no kitty-which-key build.

Run from the repo root, in a Wayland session (an OS window shows on screen):

    cargo build --release --locked -p kitty_picker --bin kitty-which-key
    PYTHONPATH=scripts:scripts/tests/picker:scripts/tests/workspaces \\
        python3 scripts/tests/float/bench_which_key_latency.py [rounds, default 30] [--target-reports-its-directory] \\
        [--against DIR]
    PYTHONPATH=scripts:scripts/tests/picker:scripts/tests/workspaces \\
        python3 scripts/tests/float/bench_which_key_latency.py --starts [starts, default 10] [--against DIR]
"""

from __future__ import annotations

import ast
import contextlib
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Final

from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import (
    FUNCTIONAL_KEYS,
    REPO,
    KeyPress,
    KittyInstance,
    Pause,
    binary,
    poll,
    shell_runs,
    shows,
    wait_until,
)
from leader_chord.popup_wait import WAIT_S
from leader_chord.trace import TRACE_LOG
from picker_live import RUNTIME_DIR, session_home, trace_lines
from pickers.commands import TITLE as COMMAND_PALETTE
from pickers.json_object import JsonObject
from pickers.launcher import BINARY as PICKER_BINARY
from pickers.launcher import TRACE_LOG as PICKER_TRACE_LOG
from pickers.windows import TITLE as WINDOW_PICKER
from which_key_live import (
    ESCAPE,
    FOCUSED,
    HELD,
    LEADER,
    LEADER_MAP,
    POPUP_PART,
    WHICH_KEY_BUILD,
    WHICH_KEY_BUILD_COMMAND,
    builds,
    checkout_copy,
    copy_conf_line,
    counting_builds,
    reporting,
    running,
    warm_up_conf_line,
    with_chords,
)

CHORD_KEY: Final = "z"
FAST_CHORD_BUDGET_MS: Final = 10.0
"""A fast chord has its action running within this of the press (median, warm)."""
KEY_HANDLER_BUDGET_MS: Final = 1.0
"""The launcher's handler takes at most this of kitty's main thread per chord key (median, warm)."""
FAST_CHORD_METRIC: Final = "ran"
PRESS_KEY_METRIC: Final = "press_key"
CHORD_KEY_METRIC: Final = f"{CHORD_KEY}_key"
FIRST_FRAME_BUDGET_MS: Final = 16.0
"""The Which-key popup's first frame is written within this of its wait ending (median, warm): with the wait of 0,
within this of the main loop's turn after the press."""
FIRST_FRAME_METRIC: Final = "first_frame_written"
"""A slow run's press to the popup's first frame written."""
WAIT_TO_FRAME_METRIC: Final = "wait_to_frame"
"""The launcher's slow run: its wait ending to the popup's first frame written, the span the first-frame budget
bounds."""
LEAF_RAN_METRIC: Final = "leaf_ran"
"""The leaf run: the leaf's key pressed with the popup showing, to the leaf's action running."""
LEAF_KEY_METRIC: Final = "leaf_key"
"""The leaf run: kitty's main thread dispatching the leaf's key, the action included when it runs inside."""
LEAF_FIGURE: Final = "the leaf pressed with the popup showing (its key to its action running)"
"""What leaf_lines and against_lines call the leaf runs' figure."""
SWITCH_TO_FRAME_METRIC: Final = "switch_to_frame"
"""The switch run: a Picker's key pressed in another Picker to the new Picker's first frame written."""
SWITCH_ASKED_METRIC: Final = "switch_asked"
"""The switch run: the key pressed to the Pickers' launcher asking kitty for the new Picker's overlay."""
SWITCH_KEY_METRIC: Final = "switch_key"
"""The switch run: kitty's main thread dispatching the key, the new Picker's open included when it runs inside."""
SWITCH_FIGURE: Final = "a Picker's key pressed in another Picker (its key to the new Picker's first frame written)"
"""What switch_lines and against_lines call the switch runs' figure."""
SWITCH_KEY_NAME: Final = "f9"
"""The key kitty.conf maps to the Window picker in each tree's private kitty (FastChordCopy.switch_map)."""
SWITCH_KEY: Final = KeyPress(FUNCTIONAL_KEYS[SWITCH_KEY_NAME])
"""SWITCH_KEY_NAME's press, pressed in the palette."""
FAST_KIND: Final = "fast"
SLOW_KIND: Final = "slow"
LEAF_KIND: Final = "leaf"
SWITCH_KIND: Final = "switch"
"""The default session's kinds per tree, each named `<the tree's label> <kind>`."""
SLOW_PAUSE: Final = Pause(0.5)
"""How long the launcher's slow run leaves its chord pending after the press before Esc: past the wait and the popup's
first frame, so the binary's report of it is heard before the chord ends."""
TARGET_REPORTS_ITS_DIRECTORY: Final = "--target-reports-its-directory"
AGAINST: Final = "--against"
WAIT_SOURCE: Final = Path("scripts/leader_chord/popup_wait.py")
"""Where a tree's launcher sets its wait before the popup (WAIT_S)."""
PICKER_KITTEN: Final = Path("scripts/picker_kitten.py")
"""A tree's Pickers' kitten, which the switch run opens the Command palette and the Window picker with."""
TREE_NEEDS: Final = (
    Path("scripts/leader_chord_kitten.py"),
    Path("scripts/leader_chord/launcher.py"),
    Path("kittens/which_key_spec.py"),
    WAIT_SOURCE,
    PICKER_KITTEN,
)
"""The files a tree given with --against must have for the bench to run its launcher."""
DEFAULT_ROUNDS: Final = 30
SETTLE_S: Final = 0.3
"""Pause between runs, so the scope call kitty makes after each launch and the closed overlay are done."""
RUN_TIMEOUT_S: Final = 5.0
RUN_ATTEMPTS: Final = 3
"""Attempts at one run: another kitty taking the compositor's focus mid-run, say, fails it."""
MAX_FAILED_ROUNDS: Final = 3
"""Rounds a session may lose to a run whose every attempt failed (another kitty holding the compositor's focus, a
stalled popup) before the bench stops. A lost round is discarded whole, so every kind's figures come from the same
rounds, named in the report, and made up by a further round."""
ORDER_SEED: Final = 7501
"""Seeds the order the kinds run in within each round, shuffled so no kind always follows the same one."""
STAMP_KITTEN: Final = """\
def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    import time

    with open({path!r}, "a") as stamps:
        stamps.write("%.6f %.9f\\n" % (time.time(), time.monotonic()))


handle_result.no_ui = True
"""
"""The chord's leaf: appends the wall clock and the monotonic clock to the stamps file."""
LEAF_TIMER_KITTEN: Final = """\
import os
import time


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    started = time.monotonic()
    boss.combine({leaf!r}, window_for_dispatch=boss.active_window)
    took = time.monotonic() - started
    with open(args[1] + ".new", "w") as out:
        out.write("%.9f" % took)
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
"""
"""Times the leaf's action alone in kitty's process, as the launcher runs a root leaf; writes the seconds to args[1]."""
TRACE_SWITCH_KITTEN: Final = """\
import os


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    if args[2] == "on":
        os.environ["KITTY_PICKER_TRACE"] = "1"
    else:
        os.environ.pop("KITTY_PICKER_TRACE", None)
    with open(args[1] + ".new", "w") as out:
        out.write("null")
    os.replace(args[1] + ".new", args[1])


handle_result.no_ui = True
"""
"""Turns the trace's switch on (args[2] `on`) or off in kitty's process: the Leader chord's kitten and the Pickers'
kitten read it at every call, so the next chord or Picker is traced or not."""
STARTS: Final = "--starts"
DEFAULT_STARTS: Final = 10
WARM_PRESSES: Final = 5
"""The warm fast chords after each start's first, which give the warm press's spread in the same kitty."""
WARM_UP_S: Final = 3.0
"""How long a start with the warm-up waits for its build before the first press; a tree without the Leader chord's
warm-up never builds, and the start's builds say so."""
WITH_WARM_UP: Final = "with the warm-up"
WITHOUT_WARM_UP: Final = "without the warm-up"
FIRST: Final = "first"
WARM: Final = "warm"
RELOAD: Final = "reload"
BUILDS: Final = "builds (count)"
"""The start-up session's count of the launcher's builds of the mode, per step (the Chord spec copy counts them)."""
EACH: Final = " #"
"""Joins a metric that a run measures several times and the number of each measure: summary pools them."""
PICKERS_WARM_UP_WATCHER: Final = """\
import sys

sys.path.insert(0, {scripts!r})

import picker_kitten
from kitty.fast_data_types import add_timer


def on_load(boss, data):
    add_timer(lambda timer_id: picker_kitten.warm_up(boss), 0, False)
"""
"""The start-up session's watcher for a kitty started without the Leader chord's warm-up: the Command palette's alone,
as picker_warmup_watcher ran it before the Leader chord warmed up too (which-key zero wait, issue 05), so the first
press pays the launcher's cold start and nothing of the Pickers'."""
Run = dict[str, float]


class BenchError(RuntimeError):
    """A run that did not complete: the popup never opened, the chord never ran, or the popup never drew."""


class TreeProblem(ValueError):
    """Why a directory given with --against is not a tree whose launcher the bench can run."""


@dataclass(frozen=True, slots=True)
class Tree:
    """A tree of this repo whose launcher the bench runs: its label (the first word of its kinds' names), its root,
    and the wait its launcher waits before the popup (its leader_chord.popup_wait.WAIT_S), in seconds."""

    label: str
    root: Path
    wait_s: float


THIS_TREE: Final = Tree("launcher", REPO, WAIT_S)


def against_tree(root: Path) -> Tree:
    """The Tree at `root`, labelled with its directory's name. Raises TreeProblem when it lacks a file of TREE_NEEDS
    or a number for WAIT_S, or its name is THIS_TREE's label."""
    if missing := [str(path) for path in TREE_NEEDS if not (root / path).is_file()]:
        raise TreeProblem(f"{root} has no {', '.join(missing)}: not a tree of this repo with the launcher")
    if root.name == THIS_TREE.label:
        raise TreeProblem(f"{root}'s name labels this tree's kinds: name it after its commit")
    return Tree(root.name, root, wait_s(root / WAIT_SOURCE))


def wait_s(source: Path) -> float:
    """WAIT_S in the Python file `source`, read without running it (`WAIT_S: Final = <number>`). Raises TreeProblem
    when it assigns WAIT_S no number."""
    for node in ast.parse(source.read_text()).body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "WAIT_S"
            and isinstance(node.value, ast.Constant)
            and isinstance(number := node.value.value, int | float)
            and not isinstance(number, bool)
        ):
            return float(number)
    raise TreeProblem(f"{source} assigns WAIT_S no number")


class LauncherBench:
    """The launcher's path, its keys handed to kitty's key dispatch on the Leader key's map: the fast chord, the press
    alone, which shows the Which-key popup, and a leaf pressed with the popup showing."""

    def __init__(self, kitty: KittyInstance, chord: FastChordCopy) -> None:
        """`chord`: the tree's copy `kitty` runs, with the chord's stamps and the LEAF_TIMER_KITTEN's source."""
        self.kitty = kitty
        self.windows = kitty.window_ids()
        """The private kitty's windows before any run."""
        self.failed_attempts: list[str] = []
        """Why each failed attempt failed."""
        self.chord = chord
        self.trace_log = kitty.config_dir / RUNTIME_DIR / TRACE_LOG
        self.picker_trace_log = kitty.config_dir / RUNTIME_DIR / PICKER_TRACE_LOG

    def _attempted(self, run: Callable[[], Run], speed: str) -> Run:
        """`run`, attempted up to RUN_ATTEMPTS times, what each failed attempt left open closed and why it failed
        added to `failed_attempts` after `speed`. Raises BenchError once every attempt failed."""
        for _ in range(RUN_ATTEMPTS):
            try:
                return run()
            except BenchError as error:
                focused = any(os_window["is_focused"] for os_window in self.kitty.ls())
                reason = str(error).splitlines()[0]
                self.failed_attempts.append(f"{speed}: {reason} (OS window focused afterwards: {focused})")
                self._recover()
        raise BenchError(f"all {RUN_ATTEMPTS} attempts failed, the last: {self.failed_attempts[-1]}")

    def _recover(self) -> None:
        """Close what a failed run left open."""
        for window_id in self.kitty.window_ids() - self.windows:
            with contextlib.suppress(RemoteControlError):  # it may close by itself meanwhile
                self.kitty.close_window(window_id)
        self._closed()

    def _closed(self) -> None:
        """Wait until only the windows open before any run are, then for SETTLE_S."""
        if not wait_until(lambda: self.kitty.window_ids() == self.windows, RUN_TIMEOUT_S):
            raise BenchError(f"the popup stayed open: {self.kitty.window_ids() - self.windows}")
        time.sleep(SETTLE_S)

    def slow(self) -> Run:
        """ctrl+space and no further key: the press to the popup's first frame written, broken down by the
        chord's trace line (popup_run); Esc ends the chord, and the run returns once the popup is gone."""
        return self._attempted(self._slow, "slow")

    def _slow(self) -> Run:
        with self._traced(self.trace_log) as count:
            handled = self.kitty.handle_keys([LEADER, SLOW_PAUSE, ESCAPE])
        line = self._line_after(self.trace_log, count)
        return popup_run(handled.pressed, handled.handled_s[0], line, self.chord.tree.wait_s)

    def leaf(self) -> Run:
        """ctrl+space, no key until the popup shows, then `z`: the leaf's key to its action running (leaf_run); the
        run returns once the popup is gone."""
        return self._attempted(self._leaf, "leaf")

    def _leaf(self) -> Run:
        self.chord.stamps.unlink(missing_ok=True)
        with self._traced(self.trace_log) as count:
            _ = self.kitty.handle_keys([LEADER])
            time.sleep(SLOW_PAUSE.seconds)  # nothing is asked of kitty while the popup opens
            # A call of its own, so that its `pressed` is kitty's clock just before the leaf's key.
            handled = self.kitty.handle_keys([KeyPress.typing(CHORD_KEY)])
        ran = poll(self._stamp, RUN_TIMEOUT_S)
        if ran is None:
            raise BenchError(f"the leaf never ran; kitty's log:\n{self.kitty.log.read_text()}")
        return leaf_run(handled.pressed, handled.handled_s[0], ran, self._line_after(self.trace_log, count))

    def switch(self) -> Run:
        """The Command palette over the Target window, then F9, the Window picker's key map, pressed in it: the key to
        the Window picker's first frame written (switch_run); Esc closes the Window picker, and the run returns once
        it is gone."""
        return self._attempted(self._switch, "switch")

    def _switch(self) -> Run:
        self._palette()
        with self._traced(self.picker_trace_log) as count:
            handled = self.kitty.handle_keys([SWITCH_KEY, SLOW_PAUSE, ESCAPE])
        line = self._line_after(self.picker_trace_log, count)
        if line.get("title") != WINDOW_PICKER:
            raise BenchError(f"the trace line after F9 is not the {WINDOW_PICKER}'s: {line}")
        return switch_run(handled.pressed, handled.handled_s[0], line)

    def _palette(self) -> None:
        """The Command palette opened over the Target window, untraced, once it shows."""
        before = self.kitty.window_ids()
        self.kitty.action("kitten", str(self.chord.picker_kitten), "commands")
        palette = self.kitty.opened_since(before, RUN_TIMEOUT_S)
        if palette is None or poll(lambda: shows(self.kitty, palette, COMMAND_PALETTE), RUN_TIMEOUT_S) is None:
            raise BenchError(f"the {COMMAND_PALETTE} never showed; kitty's log:\n{self.kitty.log.read_text()}")

    def _stamp(self) -> float | None:
        """The chord's leaf's monotonic stamp once its kitten has written its line whole; None before."""
        with contextlib.suppress(FileNotFoundError):
            if (text := self.chord.stamps.read_text()).endswith("\n"):
                return float(text.split()[1])
        return None

    def _line_after(self, log: Path, count: int) -> JsonObject:
        """The run's trace line in `log` (the chord's, or the new Picker's), the first after the `count` lines before
        the run, once the popup's binary has exited and only the windows open before any run are."""
        line = poll(lambda: lines[count] if len(lines := trace_lines(log)) > count else None, RUN_TIMEOUT_S)
        if line is None:
            raise BenchError(f"the run wrote no line to {log.name}; kitty's log:\n{self.kitty.log.read_text()}")
        if not wait_until(lambda: running(WHICH_KEY_BUILD) == [], RUN_TIMEOUT_S):
            raise BenchError("kitty-which-key still runs after the chord ended")
        self._closed()
        return line

    @contextlib.contextmanager
    def _traced(self, log: Path) -> Generator[int]:
        """The trace's switch on for the block and off after it, also when the block raises; yields the count of
        lines in the trace log `log` before the block (_line_after's `count`)."""
        count = len(trace_lines(log))
        self._trace("on")
        try:
            yield count
        finally:
            self._trace("off")

    def _trace(self, switch: str) -> None:
        """The trace's switch in kitty's process turned `switch` (`on` or `off`)."""
        _ = self.kitty.kitten_answer("trace_switch.py", TRACE_SWITCH_KITTEN, "trace switch", switch)

    def fast(self) -> Run:
        """ctrl+space and `z` at once: press to the leaf's action running, and kitty's main thread per key."""
        return self._attempted(self.fast_once, "fast")

    def fast_once(self) -> Run:
        """fast, attempted once: the first chord after kitty starts or reads kitty.conf again, which a second attempt
        would not be. Raises BenchError when it failed."""
        self.chord.stamps.unlink(missing_ok=True)
        before = self.kitty.window_ids()
        handled = self.kitty.handle_keys([LEADER, KeyPress.typing(CHORD_KEY)])
        # The leaf runs inside z's dispatch, which returned before the key kitten answered.
        if (ran := self._stamp()) is None:
            raise BenchError(f"the chord never ran; kitty's log:\n{self.kitty.log.read_text()}")
        if handled.started or self.kitty.window_ids() != before:
            raise BenchError(f"the chord started processes {set(handled.started)} or changed the windows")
        self.chord.stamps.unlink()  # the timed leaf creates the file, as the chord's leaf did
        leaf_s = self._leaf_s()
        time.sleep(SETTLE_S)
        press_s, key_s = handled.handled_s
        return {
            FAST_CHORD_METRIC: (ran - handled.pressed) * 1000,
            PRESS_KEY_METRIC: press_s * 1000,
            f"{CHORD_KEY_METRIC}_with_leaf": key_s * 1000,
            "leaf": leaf_s * 1000,
            CHORD_KEY_METRIC: (key_s - leaf_s) * 1000,
        }

    def _leaf_s(self) -> float:
        """The seconds the leaf's action alone takes in kitty's process."""
        took = self.kitty.kitten_answer("leaf_timer.py", self.chord.leaf_timer_source, "leaf timer")
        if not isinstance(took, float):
            raise BenchError(f"the leaf timer answered {took!r}")
        return took


class StartBench:
    """kitty started afresh for each run, from one checkout copy whose Chord spec counts the launcher's builds: the
    first fast chord after the start, WARM_PRESSES warm ones, and one after kitty reads kitty.conf again."""

    def __init__(self, chord: FastChordCopy, builds_log: Path) -> None:
        """`chord` as LauncherBench's; `builds_log`: where the copy's Chord spec counts the launcher's builds
        (counting_builds)."""
        self.chord = chord
        self.builds_log = builds_log
        self.failed_attempts: list[str] = []
        """Why each failed attempt at a warm chord failed."""

    def run(self, conf: Sequence[str], *, warm_up: bool) -> Run:
        """One kitty start with kitty.conf ending in `conf`, and its chords, in ms, each metric named after its
        step (FIRST, WARM numbered, RELOAD), with the builds before and at each step; with `warm_up`, the first
        press waits for the warm-up's build, at most WARM_UP_S."""
        started = builds(self.builds_log)
        with KittyInstance.private(conf, prefix="which-key-bench-") as kitty:
            kitty.settle()
            if warm_up:
                _ = wait_until(lambda: builds(self.builds_log) > started, WARM_UP_S)
            before_press = builds(self.builds_log)
            kitty.dispatch_keys([HELD, FOCUSED])
            launcher = LauncherBench(kitty, self.chord)
            try:
                first = launcher.fast_once()
                at_first = builds(self.builds_log)
                warm = [launcher.fast() for _ in range(WARM_PRESSES)]
                kitty.action("load_config_file")
                reload = launcher.fast_once()
            finally:
                self.failed_attempts.extend(launcher.failed_attempts)
            at_reload = builds(self.builds_log)
        return {
            **_step(FIRST, first),
            **{f"{WARM} {metric}{EACH}{number}": run[metric] for number, run in enumerate(warm, 1) for metric in run},
            **_step(RELOAD, reload),
            f"warm-up {BUILDS}": before_press - started,
            f"{FIRST} press {BUILDS}": at_first - before_press,
            f"{RELOAD} press {BUILDS}": at_reload - at_first,
        }


def _step(step: str, run: Run) -> Run:
    """`run`'s ran and press_key, named after `step`."""
    return {f"{step} {metric}": run[metric] for metric in (FAST_CHORD_METRIC, PRESS_KEY_METRIC)}


def popup_run(pressed_s: float, press_handled_s: float, line: JsonObject, launcher_wait_s: float) -> Run:
    """The launcher's slow run, in ms, from its chord's trace line `line` (leader_chord.trace) and its press:
    `pressed_s`, kitty's time.monotonic() just before kitty was handed the press, which its main thread took
    `press_handled_s` to dispatch; `launcher_wait_s`, the wait the launcher that wrote the line waits before the popup.

    - first_frame_written: the press to the popup's first frame written to its terminal (the binary's stamp right
      after its write returned; kitty holds the frame on its screen a few ms later);
    - wait_to_frame: the wait ending to the first frame written;
    - wait_ended: the press to the wait ending; wait_late_at_least: the least the wait fired late by: the wait ending
      less `launcher_wait_s` after the press's dispatch ended. The wait is armed inside that dispatch, so it fired this
      late or later, by at most the dispatch's own length more;
    - launcher_open: the wait ending to the open asked (the launcher: the binary looked for, the level built and
      written); kitty_open: the open asked to the overlay opened (kitty's launch, the spawn, the float host's layout);
    - binary_start: the open asked to the binary's start; ready_wait: its start to kitty ready (the overlay laid out);
      binary_frame: kitty ready to the first frame written.

    Raises BenchError for a line without the popup's stamps: no `popup` part (the popup never opened), or the binary's
    stamps missing (its report never heard: it crashed, refused the level or stalled), which is a failed run, not a
    zero.
    """
    start_ns = line.get("start_ns")
    popup = line.get("popup")
    if not isinstance(start_ns, int) or not isinstance(popup, JsonObject):
        raise BenchError(f"the popup never opened; the chord's line: {line}")
    stamps = {name: stamp for name in POPUP_PART if isinstance(stamp := popup.get(name), int)}
    if missing := [name for name in POPUP_PART if name not in stamps]:
        raise BenchError(f"no first frame on the chord's line, {', '.join(missing)} missing; the line: {line}")

    def after_press(name: str) -> float:
        return (start_ns + stamps[name] * 1000 - pressed_s * 1e9) / 1e6

    def between(earlier: str, later: str) -> float:
        return (stamps[later] - stamps[earlier]) / 1000

    return {
        FIRST_FRAME_METRIC: after_press("first_frame_us"),
        WAIT_TO_FRAME_METRIC: between("wait_ended_us", "first_frame_us"),
        "wait_ended": after_press("wait_ended_us"),
        "wait_late_at_least": after_press("wait_ended_us") - (press_handled_s + launcher_wait_s) * 1000,
        "launcher_open": between("wait_ended_us", "asked_us"),
        "kitty_open": between("asked_us", "opened_us"),
        "binary_start": between("asked_us", "started_us"),
        "ready_wait": between("started_us", "ready_us"),
        "binary_frame": between("ready_us", "first_frame_us"),
    }


def leaf_run(pressed_s: float, key_handled_s: float, ran_s: float, line: JsonObject) -> Run:
    """The launcher's leaf run, in ms: `pressed_s`, kitty's time.monotonic() just before kitty was handed the leaf's
    key, which its main thread took `key_handled_s` to dispatch; `ran_s`, the leaf's action running, on the same
    clock; `line`, the chord's trace line (leader_chord.trace).

    - leaf_ran: the leaf's key pressed to its action running;
    - leaf_key: kitty's main thread dispatching the leaf's key, the action included when it ran inside.

    Raises BenchError when the popup was not showing as the key was pressed: no first frame on the line, or one
    written after the press.
    """
    start_ns = line.get("start_ns")
    popup = line.get("popup")
    frame_us = popup.get("first_frame_us") if isinstance(popup, JsonObject) else None
    if not isinstance(start_ns, int) or not isinstance(frame_us, int):
        raise BenchError(f"the popup never drew its first frame; the chord's line: {line}")
    if start_ns + frame_us * 1000 > pressed_s * 1e9:
        raise BenchError(f"the popup's first frame came after the leaf's key was pressed; the chord's line: {line}")
    return {LEAF_RAN_METRIC: (ran_s - pressed_s) * 1000, LEAF_KEY_METRIC: key_handled_s * 1000}


def switch_run(pressed_s: float, key_handled_s: float, line: JsonObject) -> Run:
    """The launcher's switch run, in ms: `pressed_s`, kitty's time.monotonic() just before kitty was handed the
    Picker's key, which its main thread took `key_handled_s` to dispatch; `line`, the new Picker's trace line
    (crates/picker/src/trace.rs), whose start_ns is the Pickers' kitten's handler starting inside that dispatch and
    whose launcher_us and first_frame_us count from it. A tree that opens the new Picker only once kitty has removed
    the old one keeps that start too, so its figures span the wait.

    - switch_to_frame: the key pressed to the new Picker's first frame written;
    - switch_asked: the key pressed to the Pickers' launcher asking kitty for the new Picker's overlay;
    - switch_key: kitty's main thread dispatching the key, the new Picker's open included when it ran inside.

    Raises BenchError for a line without the first frame (the binary failed before drawing).
    """
    start_ns, launcher_us, frame_us = (line.get(name) for name in ("start_ns", "launcher_us", "first_frame_us"))
    if not (isinstance(start_ns, int) and isinstance(launcher_us, int) and isinstance(frame_us, int)):
        raise BenchError(f"the new Picker never drew its first frame; its line: {line}")
    started_ms = (start_ns - pressed_s * 1e9) / 1e6
    return {
        SWITCH_TO_FRAME_METRIC: started_ms + frame_us / 1000,
        SWITCH_ASKED_METRIC: started_ms + launcher_us / 1000,
        SWITCH_KEY_METRIC: key_handled_s * 1000,
    }


def _processes() -> Iterator[tuple[Path, bytes]]:
    """Every process's /proc entry and command line."""
    for entry in Path("/proc").iterdir():
        try:
            yield entry, (entry / "cmdline").read_bytes()
        except OSError:
            continue


def kitty_rss_mb(address: str) -> float | None:
    """The resident size of the private kitty listening on `address`, from /proc."""
    for entry, cmdline in _processes():
        if address.encode() in cmdline:
            with contextlib.suppress(OSError):
                for line in (entry / "status").read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) / 1024
    return None


def other_kitties(addresses: Sequence[str]) -> int:
    """The kitty processes besides the private kitties on `addresses` and their helpers: the Main kitty, other live
    tests'."""
    return sum(
        1
        for _, cmdline in _processes()
        if Path(cmdline.split(b"\0")[0].decode(errors="replace")).name == "kitty"
        and not any(address.encode() in cmdline for address in addresses)
    )


def session_line(addresses: Sequence[str], when: str) -> str:
    """Each private kitty's resident size, the load and the other kitties, `when`."""
    resident = ", ".join(
        f"{rss:.0f} MB" if (rss := kitty_rss_mb(address)) is not None else "unknown" for address in addresses
    )
    return f"{when}: private kitty RSS {resident}, load {load()}, other kitty processes {other_kitties(addresses)}"


def load() -> str:
    """The load averages over 1, 5 and 15 minutes."""
    return " ".join(f"{average:.2f}" for average in os.getloadavg())


def machine() -> str:
    """The CPU, the kernel and the session type."""
    cpu = next(
        (
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if line.startswith("model name")
        ),
        "unknown CPU",
    )
    return f"{cpu}, Linux {platform.release()}, {os.environ.get('XDG_SESSION_TYPE', 'unknown')} session"


def kitty_version() -> str:
    return subprocess.run([binary("kitty"), "--version"], capture_output=True, text=True, check=True).stdout.strip()


def build_problem(build: Path) -> str | None:
    """Why `build`, the Which-key popup's binary, is not this checkout's to bench: not built, or older than one of the
    source files cargo's dep-info beside it (`<build>.d`) lists it as built from; None when it is."""
    rebuild = f"build it with `{WHICH_KEY_BUILD_COMMAND}`"
    try:
        built = build.stat().st_mtime
        listed = build.with_name(f"{build.name}.d").read_text()
    except OSError as error:
        return f"{build} or its dep-info is missing ({error}): {rebuild}"
    # One make rule, `<build>: <source> <source> …`, a space within a path escaped by a backslash.
    sources = [Path(path.replace("\\ ", " ")) for path in re.split(r"(?<!\\) ", listed.partition(": ")[2].strip())]
    for source in sources:
        try:
            newer = source.stat().st_mtime > built
        except OSError as error:  # gone since the build, or unreadable: the build predates it
            return f"{build} was built from {source}, which cannot be read ({error.strerror}): {rebuild}"
        if newer:
            return f"{build} is older than {source}, one of its sources: {rebuild}"
    return None


@dataclass(frozen=True, slots=True)
class Distribution:
    """A metric's values over its runs, in ms: median, p10 and p90 (statistics.quantiles' default exclusive method,
    the one issues 10 and 11 recorded with), min, max, and how many."""

    median: float
    p10: float
    p90: float
    least: float
    most: float
    count: int


def distribution(values: Sequence[float]) -> Distribution:
    """The Distribution of `values`, at least one."""
    ordered = sorted(values)
    deciles = statistics.quantiles(ordered, n=10) if len(ordered) > 1 else ordered * 9
    return Distribution(statistics.median(ordered), deciles[0], deciles[-1], ordered[0], ordered[-1], len(ordered))


def summary(kind: str, runs: Sequence[Run]) -> list[str]:
    """Markdown rows: each metric's median, p10, p90, min and max over the runs that have it, in ms, and how many,
    a metric measured several times per run pooled (pooled); none for a kind with no runs."""
    rows: list[str] = []
    for metric, found in pooled(runs).items():
        spread = distribution(found)
        rows.append(
            f"| {kind} | {metric} | {spread.median:.2f} | {spread.p10:.2f} | {spread.p90:.2f} "
            f"| {spread.least:.2f} | {spread.most:.2f} | {spread.count} |"
        )
    return rows


def pooled(runs: Sequence[Run]) -> dict[str, list[float]]:
    """Each metric's values over `runs`, in the order the first run that has it names it; a metric measured several
    times per run (`<metric> #<number>`) gives one metric of every value."""
    found: dict[str, list[float]] = {}
    for run in runs:
        for metric, value in run.items():
            found.setdefault(metric.partition(EACH)[0], []).append(value)
    return found


def start_lines(results: Mapping[str, Sequence[Run]]) -> list[str]:
    """For each kind of start that ran: its first press against the warm press's spread in the same kittys (within it
    while the first press's median is at most the warm p90), and its first press after a config reload."""
    lines: list[str] = []
    for kind, runs in results.items():
        found = pooled(runs)
        first, warm, reload = (found.get(f"{step} {FAST_CHORD_METRIC}") for step in (FIRST, WARM, RELOAD))
        if not (first and warm and reload):
            continue
        spread = distribution(warm)
        median = statistics.median(first)
        lines.extend(
            (
                f"first press after kitty starts (press to its action running), {kind}: median {median:.2f} ms "
                f"(n={len(first)}), kitty's main thread on the press median "
                f"{statistics.median(found[f'{FIRST} {PRESS_KEY_METRIC}']):.2f} ms; the warm press p10 "
                f"{spread.p10:.2f}, median {spread.median:.2f}, p90 {spread.p90:.2f} ms (n={spread.count}): "
                f"{_spread_verdict(median, spread)} the warm spread",
                f"first press after a config reload (press to its action running), {kind}: median "
                f"{statistics.median(reload):.2f} ms (n={len(reload)}), kitty's main thread on the press median "
                f"{statistics.median(found[f'{RELOAD} {PRESS_KEY_METRIC}']):.2f} ms",
            )
        )
    return lines


def _spread_verdict(median: float, spread: Distribution) -> str:
    """`within` while `median` is at most `spread`'s p90, `outside` past it: the one rule for a median against a
    spread."""
    return "within" if median <= spread.p90 else "outside"


def leaf_lines(results: Mapping[str, Sequence[Run]]) -> list[str]:
    """For each kind that pressed a leaf with the popup showing: its key to its action running, kitty's main thread on
    the key, and in how many rounds the action ran inside the key's own dispatch (_inside_lines)."""
    return _inside_lines(results, LEAF_FIGURE, (LEAF_RAN_METRIC, LEAF_RAN_METRIC, LEAF_KEY_METRIC), "its action ran")


def switch_lines(results: Mapping[str, Sequence[Run]]) -> list[str]:
    """For each kind that pressed a Picker's key in another Picker: its key to the new Picker's first frame, kitty's
    main thread on the key, and in how many rounds the new Picker's overlay was asked for inside the key's own
    dispatch (_inside_lines)."""
    metrics = (SWITCH_TO_FRAME_METRIC, SWITCH_ASKED_METRIC, SWITCH_KEY_METRIC)
    return _inside_lines(results, SWITCH_FIGURE, metrics, "the new Picker's overlay was asked for")


def _inside_lines(
    results: Mapping[str, Sequence[Run]], figure: str, metrics: tuple[str, str, str], done: str
) -> list[str]:
    """For each kind whose runs measure `metrics` (the figure's metric, the moment something was `done` after the key,
    and the key's dispatch): the figure's spread, kitty's main thread on the key, and in how many rounds it was done
    inside the key's own dispatch: done at most the dispatch's length after the press, since the key's press is
    stamped just before kitty is handed it, a round counts only when it surely was."""
    shown, done_at, key = metrics
    lines: list[str] = []
    for kind, runs in results.items():
        timed = [run for run in runs if shown in run]
        if not timed:
            continue
        inside = sum(run[done_at] <= run[key] for run in timed)
        lines.append(
            f"{figure}, {kind}: {_spread_text(distribution(values(timed, shown)))}; kitty's main thread on its key "
            f"median {statistics.median(values(timed, key)):.2f} ms; {done} inside the key's own dispatch in {inside} "
            f"of {len(timed)} rounds"
        )
    return lines


AGAINST_FIGURES: Final = (
    (FAST_KIND, FAST_CHORD_METRIC, "the chord typed in the press's own turn (press to its action running)"),
    (SLOW_KIND, FIRST_FRAME_METRIC, "the press to the popup's first frame written"),
    (LEAF_KIND, LEAF_RAN_METRIC, LEAF_FIGURE),
    (SWITCH_KIND, SWITCH_TO_FRAME_METRIC, SWITCH_FIGURE),
)
"""What against_lines compares, per kind: the metric and what it measures."""


def against_lines(results: Mapping[str, Sequence[Run]], this: str, against: str) -> list[str]:
    """For each figure of AGAINST_FIGURES that both trees measured: the tree labelled `this` against the tree
    labelled `against`, each's median, p10 and p90, and this tree's median within or outside the other's spread
    (_spread_verdict)."""
    lines: list[str] = []
    for kind, metric, what in AGAINST_FIGURES:
        ours, theirs = (values(results.get(f"{label} {kind}", ()), metric) for label in (this, against))
        if not (ours and theirs):
            continue
        mine, old = distribution(ours), distribution(theirs)
        lines.append(
            f"{what}, {this} against {against}: {_tree_spread(this, mine)}, {_tree_spread(against, old)}: "
            f"{_spread_verdict(mine.median, old)} the {against} spread"
        )
    return lines


def _spread_text(spread: Distribution) -> str:
    """`median <M> ms, p10 <P>, p90 <P>`: `spread`'s median and deciles, as the figures' lines write them."""
    return f"median {spread.median:.2f} ms, p10 {spread.p10:.2f}, p90 {spread.p90:.2f}"


def _tree_spread(label: str, spread: Distribution) -> str:
    """`<label> median <M> ms (p10 <P>, p90 <P>)`: one tree's side of an against_lines line."""
    return f"{label} median {spread.median:.2f} ms (p10 {spread.p10:.2f}, p90 {spread.p90:.2f})"


def values(runs: Sequence[Run], metric: str) -> list[float]:
    """`metric`'s value in each of `runs` that has it, in order."""
    return [run[metric] for run in runs if metric in run]


def _median(runs: Sequence[Run], metric: str) -> float | None:
    found = values(runs, metric)
    return statistics.median(found) if found else None


def _judged(median_ms: float, budget_ms: float) -> str:
    """`budget <B> ms: met` or `missed`: the median judged against the budget, the one rule for every budget."""
    return f"budget {budget_ms:g} ms: {'met' if median_ms <= budget_ms else 'missed'}"


def first_frame_line(kind: str, runs: Sequence[Run]) -> str | None:
    """The first-frame budget for `kind`'s runs: wait_to_frame's spread, how many runs were over the budget, and the
    press to the first frame written; None for a kind that does not measure it."""
    frames = values(runs, WAIT_TO_FRAME_METRIC)
    if not frames:
        return None
    pressed = values(runs, FIRST_FRAME_METRIC)
    spread = distribution(frames)
    over = sum(frame > FIRST_FRAME_BUDGET_MS for frame in frames)
    return (
        f"the Which-key popup's first frame (the wait ending to the first frame written), {kind}: "
        f"{_spread_text(spread)}, min {spread.least:.2f}, "
        f"max {spread.most:.2f}, {over} of {spread.count} rounds over {FIRST_FRAME_BUDGET_MS:g} ms; "
        f"the press to the first frame written median {statistics.median(pressed):.2f} ms; "
        f"{_judged(spread.median, FIRST_FRAME_BUDGET_MS)}"
    )


def budget_lines(results: Mapping[str, Sequence[Run]]) -> list[str]:
    """Each budget a kind measures, with its median and whether it was met: the fast chord for every kind that ran a
    chord, the per-key budget for the launcher's path (met only when both chord keys meet it), and the first frame
    for the launcher's slow runs (first_frame_line)."""
    lines: list[str] = []
    for kind, runs in results.items():
        if (ran := _median(runs, FAST_CHORD_METRIC)) is not None:
            lines.append(
                f"fast chord (press to its action running), {kind}: median {ran:.2f} ms, "
                f"{_judged(ran, FAST_CHORD_BUDGET_MS)}"
            )
        press, key = _median(runs, PRESS_KEY_METRIC), _median(runs, CHORD_KEY_METRIC)
        if press is not None and key is not None:
            lines.append(
                f"kitty's main thread per chord key (the launcher's handler), {kind}: medians the press {press:.2f} ms, "
                f"{CHORD_KEY} {key:.2f} ms (its leaf's run left out), {_judged(max(press, key), KEY_HANDLER_BUDGET_MS)}"
            )
        if (first_frame := first_frame_line(kind, runs)) is not None:
            lines.append(first_frame)
    return lines


@dataclass(frozen=True, slots=True)
class Measured:
    """What measure did."""

    results: dict[str, list[Run]]
    """Each kind's runs, one per completed round."""
    failed_rounds: list[str]
    """Each discarded round, why."""
    stopped: str | None
    """Why the bench stopped short of its rounds; None once it completed them."""

    @property
    def done(self) -> int:
        """The rounds completed, each kind's runs."""
        return min((len(runs) for runs in self.results.values()), default=0)

    def incomplete(self, rounds: int) -> str | None:
        """INCOMPLETE with the rounds completed of `rounds` and why the bench stopped; None once it completed them."""
        if self.stopped is None:
            return None
        return f"INCOMPLETE: stopped after {self.done} of {rounds} rounds: {self.stopped}"


def _one_round(kinds: Mapping[str, Callable[[], Run]], names: Sequence[str]) -> dict[str, Run]:
    """One run of each kind, in the order `names`. Raises BenchError naming the kind whose run failed."""
    ran: dict[str, Run] = {}
    for kind in names:
        try:
            ran[kind] = kinds[kind]()
        except BenchError as error:
            raise BenchError(f"{kind}: {str(error).splitlines()[0]}") from error
    return ran


def _stopped(where: str, error: Exception) -> str:
    """Why the bench stopped at `where` on `error`; its whole message (kitty's log in it) goes to stderr."""
    print(f"{where}: {error}", file=sys.stderr)
    return f"{where}: {str(error).splitlines()[0]}"


def measure(kinds: Mapping[str, Callable[[], Run]], rounds: int) -> Measured:
    """`rounds` runs of each kind, one of each per round in a shuffled order, after one discarded cold run of each
    (cold caches, first imports). A round with a failed run is discarded whole and made up by a further one, at most
    MAX_FAILED_ROUNDS; past that, a failed cold run, or kitty stalling, gone or refusing a call, stops the bench with
    the rounds completed: a remote-control call to a stalled kitty times out (TimeoutError) and one to a kitty gone
    fails to connect (ConnectionError), both OSErrors."""
    results: dict[str, list[Run]] = {kind: [] for kind in kinds}
    failed: list[str] = []
    try:
        cold = _one_round(kinds, list(kinds))
    except (RuntimeError, RemoteControlError, OSError) as error:
        return Measured(results, failed, _stopped("the cold run", error))
    print(f"cold: {cold}", file=sys.stderr)
    order = random.Random(ORDER_SEED)
    names = list(kinds)
    completed = 0
    for number in range(1, rounds + MAX_FAILED_ROUNDS + 1):  # each round completes or is discarded
        if completed == rounds:
            break
        order.shuffle(names)
        try:
            ran = _one_round(kinds, names)
        except BenchError as error:
            failed.append(f"round {number}: {error}")
            if len(failed) > MAX_FAILED_ROUNDS:
                return Measured(results, failed, f"more than {MAX_FAILED_ROUNDS} rounds failed")
            continue
        except (RuntimeError, RemoteControlError, OSError) as error:  # kitty stalled, gone or refused: no next round
            return Measured(results, failed, _stopped(f"round {number}", error))
        for kind, run in ran.items():
            results[kind].append(run)
        completed += 1
    return Measured(results, failed, None)


def main(argv: Sequence[str]) -> int:
    arguments = list(argv[1:])
    try:
        against = _taken_against(arguments)
    except TreeProblem as problem:
        print(f"bench_which_key_latency: {problem}", file=sys.stderr)
        return 1
    trees = (THIS_TREE, *((against,) if against is not None else ()))
    session: Callable[[Path], int]
    if STARTS in arguments:
        arguments.remove(STARTS)
        session = partial(bench_starts, starts=int(arguments[0]) if arguments else DEFAULT_STARTS, trees=trees)
    else:
        reporting = TARGET_REPORTS_ITS_DIRECTORY in arguments
        if reporting:
            arguments.remove(TARGET_REPORTS_ITS_DIRECTORY)
        rounds = int(arguments[0]) if arguments else DEFAULT_ROUNDS
        session = partial(bench, rounds=rounds, reporting=reporting, trees=trees)
        if (problem := build_problem(WHICH_KEY_BUILD)) is not None:
            print(f"bench_which_key_latency: {problem}", file=sys.stderr)
            return 1
        if not os.access(PICKER_BINARY, os.X_OK):
            print(f"bench_which_key_latency: {PICKER_BINARY} is not installed (the switch runs)", file=sys.stderr)
            return 1
    with tempfile.TemporaryDirectory(prefix="which-key-bench-") as scratch:  # short, as checkout_copy asks
        return session(Path(scratch))


def _taken_against(arguments: list[str]) -> Tree | None:
    """The tree --against names, the option and its directory taken out of `arguments`; None without the option.
    Raises TreeProblem when no directory follows it or it is no tree the bench can run (against_tree)."""
    if AGAINST not in arguments:
        return None
    at = arguments.index(AGAINST)
    given = arguments[at + 1 : at + 2]
    del arguments[at : at + 2]
    if not given:
        raise TreeProblem(f"{AGAINST} needs the directory of the tree to bench against")
    return against_tree(Path(given[0]).resolve())


def report_a_directory_and_run_a_program(kitty: KittyInstance) -> str:
    """The private kitty's one window, the Target window, its shell reporting a directory (OSC 7) and then running a
    program in its place; what it is now, for the report."""
    (window_id,) = kitty.window_ids()
    if not shell_runs(
        kitty, window_id, f"{reporting(Path('/tmp'))}; exec sleep 3600", ["sleep", "3600"], RUN_TIMEOUT_S
    ):
        raise BenchError("the Target window's shell never ran the program")
    return "its shell reported a directory (OSC 7), then ran `sleep` in its place"


@dataclass(frozen=True, slots=True)
class FastChordCopy:
    """A copy of a tree whose Chord spec binds CHORD_KEY to a kitten stamping each run of the chord."""

    tree: Tree
    """The tree whose kittens/ the copy copies and whose scripts/ it links to."""
    stamps: Path
    """Where the fast chord's kitten stamps its runs."""
    copy: Path
    """The checkout copy's root."""
    spec: Path
    """The copy's Chord spec."""
    leader_map: str
    """kitty.conf's Leader key map, pointing into the copy."""
    leaf_timer_source: str
    """The LEAF_TIMER_KITTEN's source for the fast chord's leaf."""

    @property
    def picker_kitten(self) -> Path:
        """The copy's Pickers' kitten (its scripts/ links to the tree's)."""
        return self.copy / PICKER_KITTEN

    @property
    def switch_map(self) -> str:
        """kitty.conf's map of SWITCH_KEY to the Window picker, through the copy's Pickers' kitten."""
        return f"map {SWITCH_KEY_NAME} kitten {self.picker_kitten} windows"


def fast_chord_copy(scratch: Path, tree: Tree, name: str) -> FastChordCopy:
    """The FastChordCopy of `tree` in `scratch`, the copy and its files named after `name` (short, as checkout_copy
    asks)."""
    stamps = scratch / f"{name}.stamps"
    stamp_kitten = scratch / f"{name}_stamp.py"
    stamp_kitten.write_text(STAMP_KITTEN.format(path=str(stamps)))
    leaf = f"kitten {stamp_kitten}"
    copy = scratch / name
    spec = checkout_copy(copy, tree.root)
    with_chords(spec, {CHORD_KEY: leaf})
    return FastChordCopy(
        tree, stamps, copy, spec, copy_conf_line(LEADER_MAP, copy), LEAF_TIMER_KITTEN.format(leaf=leaf)
    )


def _copies(scratch: Path, trees: Sequence[Tree]) -> list[FastChordCopy]:
    """Each tree's FastChordCopy in `scratch`, in order."""
    return [fast_chord_copy(scratch, tree, f"w{number}") for number, tree in enumerate(trees)]


def _settled(kitties: Sequence[KittyInstance], *, reporting: bool) -> str:
    """Every private kitty settled (with `reporting`, its Target window reporting a directory and running a program),
    then, once all are open, told its OS window has focus with the compositor's focus callbacks dropped: the last
    kitty to open took the compositor's focus. The Target window, for the report."""
    target = "/bin/sh at its prompt, reporting no directory"
    for kitty in kitties:
        kitty.settle()
        if reporting:
            target = report_a_directory_and_run_a_program(kitty)
            kitty.settle()
    for kitty in kitties:
        kitty.dispatch_keys([HELD, FOCUSED])
    return target


def _tree_line(tree: Tree) -> str:
    return f"tree {tree.label}: {tree.root}, its launcher's wait before the popup {tree.wait_s * 1000:g} ms"


def bench(scratch: Path, rounds: int, *, reporting: bool, trees: Sequence[Tree]) -> int:
    """The default session: each tree's fast, slow, leaf and switch kinds, each tree in a private kitty of its own,
    every kitty open for the whole session."""
    chords = _copies(scratch, trees)
    built = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(WHICH_KEY_BUILD.stat().st_mtime))
    with contextlib.ExitStack() as stack:
        _ = stack.enter_context(session_home((WHICH_KEY_BUILD, PICKER_BINARY)))
        kitties = [
            stack.enter_context(KittyInstance.private((chord.leader_map, chord.switch_map), prefix="which-key-bench-"))
            for chord in chords
        ]
        target = _settled(kitties, reporting=reporting)
        addresses = [kitty.address for kitty in kitties]
        start = session_line(addresses, "start")
        launchers = [LauncherBench(kitty, chord) for kitty, chord in zip(kitties, chords, strict=True)]
        kinds = {
            f"{launcher.chord.tree.label} {kind}": run
            for launcher in launchers
            for kind, run in (
                (FAST_KIND, launcher.fast),
                (SLOW_KIND, launcher.slow),
                (LEAF_KIND, launcher.leaf),
                (SWITCH_KIND, launcher.switch),
            )
        }
        measured = measure(kinds, rounds)
        end = session_line(addresses, "end")
    session = (
        f"date: {time.strftime('%Y-%m-%d %H:%M')}",
        f"kitty-which-key: {WHICH_KEY_BUILD}, built {built}; kitty-picker: {PICKER_BINARY.resolve()}",
        *(_tree_line(tree) for tree in trees),
        f"private kitties: one per tree, open together for the whole session ({len(kitties)}); the RSS is each one's",
        f"Target window: {target}",
        "traced: the slow, leaf and switch runs only (the trace's switch on just before each, off right after)",
        start,
        end,
    )
    verdicts = [
        *budget_lines(measured.results),
        *leaf_lines(measured.results),
        *switch_lines(measured.results),
        *(line for tree in trees[1:] for line in against_lines(measured.results, THIS_TREE.label, tree.label)),
    ]
    report(session, rounds, _labelled_failures(launchers), measured, verdicts)
    return 0 if measured.stopped is None else 1


def bench_starts(scratch: Path, starts: int, trees: Sequence[Tree]) -> int:
    """The start-up session: `starts` rounds of one kitty start of each kind: this tree with the Leader chord's
    warm-up (the copy's picker_warmup_watcher, as kitty.conf names it) and without it (PICKERS_WARM_UP_WATCHER), and
    each other tree with its own watcher, waiting for no build."""
    starter, *others = [_counting_start(scratch, copy) for copy in _copies(scratch, trees)]
    chord = starter.chord
    pickers_only = scratch / "pickers_warm_up.py"
    pickers_only.write_text(PICKERS_WARM_UP_WATCHER.format(scripts=str(chord.copy / "scripts")))
    kinds: dict[str, Callable[[], Run]] = {
        WITH_WARM_UP: partial(starter.run, (chord.leader_map, warm_up_conf_line(chord.copy)), warm_up=True),
        WITHOUT_WARM_UP: partial(starter.run, (chord.leader_map, f"watcher {pickers_only}"), warm_up=False),
    }
    for other in others:
        conf = (other.chord.leader_map, warm_up_conf_line(other.chord.copy))
        kinds[other.chord.tree.label] = partial(other.run, conf, warm_up=False)
    with session_home(()):
        start = f"start: load {load()}"
        measured = measure(kinds, starts)
        end = f"end: load {load()}"
    session = (
        f"date: {time.strftime('%Y-%m-%d %H:%M')}",
        *(_tree_line(tree) for tree in trees),
        f"kitty starts: each run a private kitty started afresh; {WITHOUT_WARM_UP} runs the Command palette's "
        f"warm-up alone; each other tree runs its own watcher; the first press, then {WARM_PRESSES} warm ones, then "
        "one after load_config_file",
        start,
        end,
    )
    report(session, starts, _labelled_failures([starter, *others]), measured, start_lines(measured.results))
    return 0 if measured.stopped is None else 1


def _counting_start(scratch: Path, copy: FastChordCopy) -> StartBench:
    """The StartBench of `copy`, its Chord spec counting the launcher's builds into `<scratch>/<copy's name>.builds`
    (counting_builds)."""
    builds_log = scratch / f"{copy.copy.name}.builds"
    counting_builds(copy.spec, builds_log)
    return StartBench(copy, builds_log)


def _labelled_failures(runners: Sequence[LauncherBench | StartBench]) -> list[str]:
    """Why each attempt of `runners` failed, each named after its tree's label."""
    return [f"{runner.chord.tree.label} {reason}" for runner in runners for reason in runner.failed_attempts]


def rounds_lines(rounds: int, measured: Measured) -> list[str]:
    """The rounds completed of `rounds`, each discarded round and why, and INCOMPLETE with the reason when the bench
    stopped short."""
    incomplete = measured.incomplete(rounds)
    return [
        f"rounds: {measured.done} of {rounds}, order seed {ORDER_SEED}, one cold run of each kind discarded",
        f"failed rounds (each discarded whole, at most {MAX_FAILED_ROUNDS}): {len(measured.failed_rounds)}",
        *(f"  {reason}" for reason in measured.failed_rounds),
        *((incomplete,) if incomplete is not None else ()),
    ]


def report(
    session: Sequence[str], rounds: int, failed_attempts: Sequence[str], measured: Measured, verdicts: Sequence[str]
) -> None:
    """The session, the rounds, every failed attempt, the table and the `verdicts` on it (the budgets, say); an
    INCOMPLETE session says so last as well."""
    lines = [
        f"kitty: {kitty_version()}",
        f"machine: {machine()}",
        *session,
        *rounds_lines(rounds, measured),
        f"failed attempts (cold runs and discarded rounds included): {len(failed_attempts)}",
        *(f"  {reason}" for reason in failed_attempts),
        "| runs | metric (ms) | median | p10 | p90 | min | max | n |",
        "|---|---|---|---|---|---|---|---|",
        *(row for kind, kind_runs in measured.results.items() for row in summary(kind, kind_runs)),
        *verdicts,
    ]
    if (incomplete := measured.incomplete(rounds)) is not None:
        lines.append(incomplete)
    print("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main(sys.argv))

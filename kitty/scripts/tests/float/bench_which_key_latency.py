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
first-frame budget bounds; the rows after them break it down by the line's stamps. Only these runs are traced: a no-UI
kitten turns the trace's switch on in kitty's process just before each and off right after it, so the fast runs run
with the trace off.

Budgets (the PRD's Budgets: medians, warm), printed after the table:

- fast chord: ran within 10 ms of the press;
- kitty's main thread per chord key, the launcher's handler: at most 1 ms for press_key and for z_key alike;
- the Which-key popup's first frame: wait_to_frame within 16 ms of the wait ending (so within 116 ms of the press),
  printed with its spread and how many rounds were over, since kitty's open varies from one session to the next.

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

Run from the repo root, in a Wayland session (an OS window shows on screen):

    cargo build --release --locked -p kitty_picker --bin kitty-which-key
    PYTHONPATH=scripts:scripts/tests/picker:scripts/tests/workspaces \\
        python3 scripts/tests/float/bench_which_key_latency.py [rounds, default 30] [--target-reports-its-directory]
"""

from __future__ import annotations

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
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import (
    KeyPress,
    KittyInstance,
    Pause,
    binary,
    poll,
    shell_runs,
    wait_until,
)
from leader_chord.popup_wait import WAIT_S
from leader_chord.trace import TRACE_LOG
from picker_live import RUNTIME_DIR, session_home, trace_lines
from pickers.json_object import JsonObject
from which_key_live import (
    ESCAPE,
    FOCUSED,
    HELD,
    LEADER,
    LEADER_MAP,
    POPUP_PART,
    WHICH_KEY_BUILD,
    WHICH_KEY_BUILD_COMMAND,
    checkout_copy,
    copy_conf_line,
    reporting,
    running,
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
"""The Which-key popup's first frame is written within this of its wait ending (median, warm): within 116 ms of the
last key."""
FIRST_FRAME_METRIC: Final = "first_frame_written"
"""A slow run's press to the popup's first frame written."""
WAIT_TO_FRAME_METRIC: Final = "wait_to_frame"
"""The launcher's slow run: its wait ending to the popup's first frame written, the span the first-frame budget
bounds."""
SLOW_PAUSE: Final = Pause(0.5)
"""How long the launcher's slow run leaves its chord pending after the press before Esc: past the wait and the popup's
first frame, so the binary's report of it is heard before the chord ends."""
TARGET_REPORTS_ITS_DIRECTORY: Final = "--target-reports-its-directory"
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
"""Turns the trace's switch on (args[2] `on`) or off in kitty's process: the Leader chord's kitten reads it at every
call, so the next chord is traced or not."""
Run = dict[str, float]


class BenchError(RuntimeError):
    """A run that did not complete: the popup never opened, the chord never ran, or the popup never drew."""


class LauncherBench:
    """The launcher's path, its keys handed to kitty's key dispatch on the Leader key's map: the fast chord, and the
    press alone, which shows the Which-key popup."""

    def __init__(self, kitty: KittyInstance, stamps: Path, leaf_timer_source: str) -> None:
        """`stamps`: the chord's stamps; `leaf_timer_source`: the LEAF_TIMER_KITTEN's source."""
        self.kitty = kitty
        self.windows = kitty.window_ids()
        """The private kitty's windows before any run."""
        self.failed_attempts: list[str] = []
        """Why each failed attempt failed."""
        self.stamps = stamps
        self.leaf_timer_source = leaf_timer_source
        self.trace_log = kitty.config_dir / RUNTIME_DIR / TRACE_LOG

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
        count = len(trace_lines(self.trace_log))
        self._trace("on")
        try:
            handled = self.kitty.handle_keys([LEADER, SLOW_PAUSE, ESCAPE])
        finally:
            self._trace("off")
        line = poll(lambda: lines[count] if len(lines := trace_lines(self.trace_log)) > count else None, RUN_TIMEOUT_S)
        if line is None:
            raise BenchError(f"the chord wrote no trace line; kitty's log:\n{self.kitty.log.read_text()}")
        if not wait_until(lambda: running(WHICH_KEY_BUILD) == [], RUN_TIMEOUT_S):
            raise BenchError("kitty-which-key still runs after Esc")
        self._closed()
        return popup_run(handled.pressed, handled.handled_s[0], line)

    def _trace(self, switch: str) -> None:
        """The trace's switch in kitty's process turned `switch` (`on` or `off`)."""
        _ = self.kitty.kitten_answer("trace_switch.py", TRACE_SWITCH_KITTEN, "trace switch", switch)

    def fast(self) -> Run:
        """ctrl+space and `z` at once: press to the leaf's action running, and kitty's main thread per key."""
        return self._attempted(self._fast, "fast")

    def _fast(self) -> Run:
        self.stamps.unlink(missing_ok=True)
        before = self.kitty.window_ids()
        handled = self.kitty.handle_keys([LEADER, KeyPress.typing(CHORD_KEY)])
        # The leaf runs inside z's dispatch, which returned before the key kitten answered.
        if not self.stamps.exists():
            raise BenchError(f"the chord never ran; kitty's log:\n{self.kitty.log.read_text()}")
        ran = float(self.stamps.read_text().split()[1])
        if handled.started or self.kitty.window_ids() != before:
            raise BenchError(f"the chord started processes {set(handled.started)} or changed the windows")
        self.stamps.unlink()  # the timed leaf creates the file, as the chord's leaf did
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
        took = self.kitty.kitten_answer("leaf_timer.py", self.leaf_timer_source, "leaf timer")
        if not isinstance(took, float):
            raise BenchError(f"the leaf timer answered {took!r}")
        return took


def popup_run(pressed_s: float, press_handled_s: float, line: JsonObject) -> Run:
    """The launcher's slow run, in ms, from its chord's trace line `line` (leader_chord.trace) and its press:
    `pressed_s`, kitty's time.monotonic() just before kitty was handed the press, which its main thread took
    `press_handled_s` to dispatch.

    - first_frame_written: the press to the popup's first frame written to its terminal (the binary's stamp right
      after its write returned; kitty holds the frame on its screen a few ms later);
    - wait_to_frame: the wait ending to the first frame written;
    - wait_ended: the press to the wait ending; wait_late_at_least: the least the wait fired late by: the wait ending
      less WAIT_S after the press's dispatch ended. The wait is armed inside that dispatch, so it fired this late or
      later, by at most the dispatch's own length more;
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
        "wait_late_at_least": after_press("wait_ended_us") - (press_handled_s + WAIT_S) * 1000,
        "launcher_open": between("wait_ended_us", "asked_us"),
        "kitty_open": between("asked_us", "opened_us"),
        "binary_start": between("asked_us", "started_us"),
        "ready_wait": between("started_us", "ready_us"),
        "binary_frame": between("ready_us", "first_frame_us"),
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


def other_kitties(address: str) -> int:
    """The kitty processes besides the private kitty on `address` and its helpers: the Main kitty, other live tests'."""
    return sum(
        1
        for _, cmdline in _processes()
        if Path(cmdline.split(b"\0")[0].decode(errors="replace")).name == "kitty" and address.encode() not in cmdline
    )


def session_line(address: str, when: str) -> str:
    """The private kitty's resident size, the load and the other kitties, `when`."""
    rss = kitty_rss_mb(address)
    load = " ".join(f"{average:.2f}" for average in os.getloadavg())
    resident = f"{rss:.0f} MB" if rss is not None else "unknown"
    return f"{when}: private kitty RSS {resident}, load {load}, other kitty processes {other_kitties(address)}"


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
    """Markdown rows: each metric's median, p10, p90, min and max over the runs that have it, in ms, and how many;
    none for a kind with no runs."""
    rows: list[str] = []
    for metric in runs[0] if runs else ():
        spread = distribution(values(runs, metric))
        rows.append(
            f"| {kind} | {metric} | {spread.median:.2f} | {spread.p10:.2f} | {spread.p90:.2f} "
            f"| {spread.least:.2f} | {spread.most:.2f} | {spread.count} |"
        )
    return rows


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
        f"median {spread.median:.2f} ms, p10 {spread.p10:.2f}, p90 {spread.p90:.2f}, min {spread.least:.2f}, "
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
    reporting = TARGET_REPORTS_ITS_DIRECTORY in arguments
    if reporting:
        arguments.remove(TARGET_REPORTS_ITS_DIRECTORY)
    rounds = int(arguments[0]) if arguments else DEFAULT_ROUNDS
    if (problem := build_problem(WHICH_KEY_BUILD)) is not None:
        print(f"bench_which_key_latency: {problem}", file=sys.stderr)
        return 1
    # Short, as checkout_copy asks.
    with tempfile.TemporaryDirectory(prefix="which-key-bench-") as scratch:
        return bench(Path(scratch), rounds, reporting=reporting)


def report_a_directory_and_run_a_program(kitty: KittyInstance) -> str:
    """The private kitty's one window, the Target window, its shell reporting a directory (OSC 7) and then running a
    program in its place; what it is now, for the report."""
    (window_id,) = kitty.window_ids()
    if not shell_runs(
        kitty, window_id, f"{reporting(Path('/tmp'))}; exec sleep 3600", ["sleep", "3600"], RUN_TIMEOUT_S
    ):
        raise BenchError("the Target window's shell never ran the program")
    return "its shell reported a directory (OSC 7), then ran `sleep` in its place"


def bench(scratch: Path, rounds: int, *, reporting: bool) -> int:
    stamps = scratch / "chord.stamps"
    stamp_kitten = scratch / "stamp_kitten.py"
    stamp_kitten.write_text(STAMP_KITTEN.format(path=str(stamps)))
    leaf = f"kitten {stamp_kitten}"
    copy = scratch / "wk"
    spec = checkout_copy(copy)
    with_chords(spec, {CHORD_KEY: leaf})
    conf = (copy_conf_line(LEADER_MAP, copy),)
    built = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(WHICH_KEY_BUILD.stat().st_mtime))
    with (
        session_home((WHICH_KEY_BUILD,)),
        KittyInstance.private(conf, prefix="which-key-bench-") as kitty,
    ):
        kitty.settle()
        target = "/bin/sh at its prompt, reporting no directory"
        if reporting:
            target = report_a_directory_and_run_a_program(kitty)
            kitty.settle()
        kitty.dispatch_keys([HELD, FOCUSED])
        start = session_line(kitty.address, "start")
        launcher = LauncherBench(kitty, stamps, LEAF_TIMER_KITTEN.format(leaf=leaf))
        measured = measure({"launcher fast": launcher.fast, "launcher slow": launcher.slow}, rounds)
        end = session_line(kitty.address, "end")
    session = (
        f"date: {time.strftime('%Y-%m-%d %H:%M')}",
        f"kitty-which-key: {WHICH_KEY_BUILD}, built {built}",
        f"Target window: {target}",
        "traced: the launcher slow runs only (the trace's switch on just before each, off right after)",
        start,
        end,
    )
    report(session, rounds, [f"launcher {reason}" for reason in launcher.failed_attempts], measured)
    return 0 if measured.stopped is None else 1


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


def report(session: Sequence[str], rounds: int, failed_attempts: Sequence[str], measured: Measured) -> None:
    """The session, the rounds, every failed attempt, the table and the budgets; an INCOMPLETE session says so last
    as well."""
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
        *budget_lines(measured.results),
    ]
    if (incomplete := measured.incomplete(rounds)) is not None:
        lines.append(incomplete)
    print("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main(sys.argv))

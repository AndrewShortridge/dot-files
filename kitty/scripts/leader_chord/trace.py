"""The trace of a Leader chord: when the press and each key were handled, and how the chord ended.

kitty running with KITTY_PICKER_TRACE=1 in its environment, the Picker's switch (only the value `1` turns it on),
turns it on with the Picker's own trace: the kitten stamps its handler's start (time.monotonic_ns) at every call, and
the launcher appends one line per chord to TRACE_LOG in $XDG_RUNTIME_DIR, beside the Picker's trace log
(pickers.launcher.TRACE_LOG). With the switch off the kitten stamps nothing and nothing here runs: no clock is read and
no file written. The kitten reads the switch from kitty's environment at every call, so setting or clearing it in a
running kitty (`os.environ` in kitty's process) turns the trace on or off from the next press: a chord pressed with it
on writes its line (keys heard after it was cleared left out), and a chord pressed with it off writes none.

A line is one JSON object, its times on CLOCK_MONOTONIC from the press:

    {"start_ns":81234567890123,"press":true,"keys":[{"key":"g","us":850},{"key":"o","us":1900}],"end_us":1985,
    "end":"ran"}

(on one line). `start_ns`: when the kitten's handler started for the press, in ns, as the Picker's line has it.
`press`: false for the line a copy of the launcher loaded afresh mid-chord writes for a chord an older copy started:
that copy's stamps went with it, and `start_ns` is the key's the new copy heard. `keys`: each key the launcher heard,
in order, by the name the mode hands it back with (`key`) or a kitty root shortcut by its action (`shortcut`), each at
`us` µs after `start_ns`. `end_us`: when the chord ended: its mode off kitty's stack, before a leaf's action runs. `end`,
last: an Ending's word. Parts later issues add (the Which-key popup's stamps) go before `end_us`, left out of a chord
that lacks them rather than null, so a chord without them keeps this line.

A chord that showed the Which-key popup also has its `popup` part, before `end_us`, its stamps µs after `start_ns` too:

    "popup":{"wait_ended_us":101800,"asked_us":104300,"opened_us":124900,"started_us":106100,"ready_us":125100,
    "first_frame_us":127000}

`wait_ended_us`: the wait ended (kitty's timer called the launcher). `asked_us`: the launcher asked kitty for the
popup's overlay, the first level already written to its pipe (so the span after `wait_ended_us` is the launcher's
own: the binary looked for, kitty's float internals loaded, the level built with its counts and written).
`opened_us`: kitty had made the overlay and started the binary in it (the float host's layout and the spawn).
Then the binary's own stamps, from its report (leader_chord.popup): `started_us`, its start; `ready_us`, kitty having
laid the overlay out; `first_frame_us`, its first frame written to the overlay's terminal; kitty reads, parses and
renders it after that, measured 2.5 to 5 ms later, so the popup is on screen a few milliseconds after this stamp,
never before it. The binary stamps CLOCK_MONOTONIC too, the one system-wide clock, so its stamps and the launcher's
compare directly; it counts them from `asked_us`, the stamp it is started with. The wait ending to the first frame is
`first_frame_us - wait_ended_us`. `started_us` may come before `opened_us`: kitty starts the binary inside the open.

The binary reports once its first frame is written; nothing waits for that report. A chord that ends before it is
heard (Esc, a kitty shortcut or a focus loss handled while kitty is still opening the popup or within a few
milliseconds of its first frame, a binary that died before drawing, a refused level) writes its line with the
launcher's stamps alone, and a report heard after the line was written is dropped. A chord whose popup never opened
(typed without a pause, its tab floating something, the binary not installed, an open that failed) has no `popup`
part: its line is the line it had before the popup was traced.

The line goes to the log in one write to a file opened to append: lines of overlapping writers stay whole. The append
runs inside kitty's process, so it never waits and never raises: the log is opened non-blocking (a FIFO nobody reads
fails at once, as does a full pipe), and a log that cannot be appended to is named on kitty's stderr, itself allowed
to fail, the line then lost and the chord unharmed.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Final, Literal

from leader_chord.level import TraceReport

TRACE_LOG: Final = "kitty-which-key.trace"
"""The trace log in $XDG_RUNTIME_DIR: one line per traced chord."""
_ENCODER: Final = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))

Heard = Literal["key", "shortcut"]
"""What the launcher heard: a key the mode handed back, or a kitty root shortcut the mode's copy of it handed back."""


class Ending(Enum):
    """How a chord ended, by its word in the trace line."""

    RAN = "ran"
    """A leaf ran: kitty ran its action, kitty itself showing any failure of that action, or it only closed the Picker
    that gave way to the chord."""
    CANCELLED = "cancelled"
    """The chord ended with nothing of its own run: Esc, a Leader key, Backspace at the root, a kitty shortcut, the
    Target window losing focus or closing, or closed before its leaf ran."""
    FAILED = "failed"
    """kitty ran nothing for the leaf, or the launcher failed: a call that raised, a kitty internal missing, a press
    over no window, a mode taken off kitty's stack by something else, or the launcher's source changing mid-chord."""


@dataclass(frozen=True, slots=True)
class Tracing:
    """The trace of one kitten call: when the kitten's handler started, the clock that stamped it (CLOCK_MONOTONIC,
    ns), and the trace log."""

    started: int
    clock: Callable[[], int]
    log: Path


def tracing(started: int | None) -> Tracing | None:
    """The trace of a kitten call whose handler started at `started` on time.monotonic_ns, logging to TRACE_LOG in
    $XDG_RUNTIME_DIR; None while the trace is off (`started` None) or $XDG_RUNTIME_DIR is not set."""
    if started is None:
        return None
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime_dir:
        return None
    return Tracing(started, time.monotonic_ns, Path(runtime_dir) / TRACE_LOG)


@dataclass(slots=True)
class _PopupStamps:
    """The Which-key popup's stamps of one chord, each None until stamped."""

    wait_ended: int | None = None
    asked: int | None = None
    opened: int | None = None
    report: TraceReport | None = None
    """The binary's report, its stamps µs after `asked`."""

    def part(self, start: int) -> dict[str, int] | None:
        """The line's `popup` part, µs after `start`; None while the popup has not opened (`opened` is stamped only
        after `wait_ended` and `asked`)."""
        if self.wait_ended is None or self.asked is None or self.opened is None:
            return None
        asked_us = (self.asked - start) // 1_000
        part = {
            "wait_ended_us": (self.wait_ended - start) // 1_000,
            "asked_us": asked_us,
            "opened_us": (self.opened - start) // 1_000,
        }
        if self.report is not None:
            part["started_us"] = asked_us + self.report.started_us
            part["ready_us"] = asked_us + self.report.ready_us
            part["first_frame_us"] = asked_us + self.report.first_frame_us
        return part


class ChordTrace:
    """One chord's stamps, from its press (`tracing`'s start) to its end, and the writing of its line."""

    __slots__ = ("_heard", "_popup", "_pressed", "_tracing")

    def __init__(self, tracing: Tracing, *, pressed: bool = True) -> None:
        """The trace of a chord pressed at `tracing.started`; with `pressed` False, of a chord whose press this copy
        of the launcher never saw, `tracing.started` being the first key it heard."""
        self._tracing = tracing
        self._pressed = pressed
        self._heard: list[tuple[Heard, str, int]] = []
        self._popup = _PopupStamps()

    def hear(self, heard: Heard, name: str, at: int) -> None:
        """Stamp the key or kitty shortcut `name` the kitten's handler started on at `at`."""
        self._heard.append((heard, name, at))

    def now(self) -> int:
        """The trace's clock, read."""
        return self._tracing.clock()

    def wait_ended(self) -> None:
        """Stamp the popup's wait ending now."""
        self._popup.wait_ended = self.now()

    def asked(self) -> int:
        """Stamp the launcher asking kitty for the popup's overlay now, its first level written: the stamp the binary
        is started with (`--trace=<ns>`), its report counting from it."""
        self._popup.asked = at = self.now()
        return at

    def opened(self) -> None:
        """Stamp the popup's overlay opened, its binary started, now."""
        self._popup.opened = self.now()

    def reported(self, report: TraceReport) -> None:
        """Hold the binary's report for the line. Heard after the line was written, it is dropped."""
        self._popup.report = report

    def write(self, ending: Ending, ended: int | None = None) -> None:
        """Append the chord's line to the trace log: the chord ended `ending` at `ended`, now when None. A log that
        cannot be appended to is named in kitty's log, never raised: the chord has ended, perhaps inside kitty's focus
        callback, where no error window may open."""
        start = self._tracing.started
        end = self.now() if ended is None else ended
        line: dict[str, object] = {
            "start_ns": start,
            "press": self._pressed,
            "keys": [{heard: name, "us": (at - start) // 1_000} for heard, name, at in self._heard],
        }
        popup = self._popup.part(start)
        if popup is not None:
            line["popup"] = popup
        line["end_us"] = (end - start) // 1_000
        line["end"] = ending.value
        _append(self._tracing.log, f"{_ENCODER.encode(line)}\n".encode())


def write_unpressed(tracing: Tracing, heard: Heard, name: str) -> None:
    """Write the line of a chord whose press this copy of the launcher never saw, failed: the key or kitty shortcut
    `name` it heard at `tracing.started` was handed back by an older copy's mode."""
    trace = ChordTrace(tracing, pressed=False)
    trace.hear(heard, name, tracing.started)
    trace.write(Ending.FAILED)


def _append(log: Path, line: bytes) -> None:
    try:
        descriptor = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC | os.O_NONBLOCK, 0o600)
        try:
            written = os.write(descriptor, line)
        finally:
            os.close(descriptor)
    except OSError as error:
        failure = str(error)
    else:
        if written == len(line):
            return
        failure = f"{written} of {len(line)} bytes written"
    with contextlib.suppress(OSError):  # kitty's stderr broken too: the line is lost, the chord unharmed
        print(f"Leader chord: cannot append to the trace log {log}: {failure}", file=sys.stderr)

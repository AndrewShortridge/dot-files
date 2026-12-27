"""The Which-key popup as the launcher opens it: an ordinary float of the float host at the bottom right of the tab
area, its program `kitty-which-key` (BINARY) started without forking kitty (kitty_float.spawn), and the pipe the
launcher sends it levels on (LevelPipe).

The binary is looked for in kitty_float.spawn.INSTALL_DIR, as `kitty-picker` is, never on PATH; a test points HOME
elsewhere (live) or hands its own (unit). It is looked for only as the wait ends, on every pause: a missing binary
opens nothing and starts nothing, and the launcher ends the chord with kitty's error window naming the binary's path
and the command that installs it (NotInstalled), in the Pickers' words. A chord typed without a pause never looks.

The popup opens only when the tab floats nothing (claim_unfloated): over a Picker or another float the chords still
run, with no popup. The level travels on a pipe of the launcher's own, handed to the binary as a second fd beside the
ready fd: the launcher keeps the write end, non-blocking, so kitty's main thread never waits on the binary, and
closing it is the popup's close (the binary reads end-of-file, restores its terminal and exits; kitty closes the
overlay as its program exits). The first level is written before the launch, into the empty pipe, so the binary finds
it as it starts; each level change while the popup shows writes the next, which the binary draws in its place.

The launcher also keeps the popup's overlay (OpenPopup) with the float package's run-after-close path on it
(kitty_float.runner.RunAfterClose), as the Pickers' launcher does for a picked row: a leaf or a kitty shortcut pressed
while the popup shows closes the overlay itself and runs once kitty has removed it, on a later tick of kitty's main
loop, against the Target window, so nothing it does sees the overlay as kitty's active window or the tab still
floating it. The binary asks the float host for nothing but its box size. The one deliberate other user var is its
report (leader_chord.level.REPORT_VAR, read_report), which the popup hears (_Reports):

- a level it refused (another message version, or a malformed level), set instead of drawing it: the popup hands the
  launcher what kitty's error window says (refusal_message): for another version, both versions, the binary's path and
  the command that installs it again. The error shows once kitty has removed the popup's overlay (OpenPopup.fail), so
  it never opens over the dying popup;
- with the chord traced, its own stamps, once its first frame is written: the popup hands them to the chord's trace. A
  trace report the launcher cannot read, or one heard with the trace off, is dropped: the line goes without the
  binary's stamps and the chord is unharmed.

Every other user var is dropped.

With the chord traced, the open stamps the chord's trace (leader_chord.trace): the launcher asking kitty for the
overlay, a stamp the binary is started with (`--trace=<ns>`, as `kitty-picker` is), and the overlay opened. Untraced,
the binary is started without the stamp and the open reads no clock.

Everything a popup needs beyond the timer (kitty's float internals, the no-fork launch) is loaded only as the wait
ends, never on a press or a key.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from kitty_float.host import (
    Claim,
    FloatBoss,
    Kind,
    KittyInternals,
    KittyWindow,
    claim_unfloated,
    kitty_attribute,
    kitty_module,
    load_internals,
    open_float,
)
from kitty_float.runner import RunAfterClose
from kitty_float.spawn import INSTALL, INSTALL_DIR, from_another_build, load_no_fork, not_installed

from leader_chord.level import (
    REPORT_VAR,
    Level,
    OtherVersion,
    Refusal,
    Refused,
    TraceReport,
    Unreadable,
    UnreadableTrace,
    encode,
    read_report,
)
from leader_chord.popup_wait import Timer
from leader_chord.trace import ChordTrace

BINARY: Final = INSTALL_DIR / "kitty-which-key"
"""The popup's binary, where kitty_float.spawn.INSTALL puts it."""
_RELIED_ON_BY: Final = "the Which-key popup (scripts/leader_chord/popup.py)"


def _never_reopened(_window_id: int) -> None:
    raise RuntimeError("the Which-key popup opens only as the launcher's wait ends, never in another float's place")


KIND: Final = Kind("which-key popup", _never_reopened, gives_way_to_leader_chord=True)
"""The popup's float kind. It never opens in another float's place (claim_unfloated), so it is never reopened; a
Leader chord pressed in its tab takes its Target window, as over a Picker."""


class LevelPipe:
    """The launcher's end of the pipe to an open popup's binary: send a level, close. Non-blocking: a level the pipe
    cannot take whole at once raises rather than waits."""

    __slots__ = ("_fd",)

    def __init__(self, fd: int) -> None:
        """Own the write end `fd`, made non-blocking here."""
        os.set_blocking(fd, False)
        self._fd: int | None = fd

    def send(self, level: Level) -> None:
        """Write `level` as one line. Raises BlockingIOError when the pipe cannot take the whole line now (the binary
        is not reading), BrokenPipeError once the binary has gone (kitty's Python ignores SIGPIPE), and ValueError
        once closed; kitty's main thread never waits."""
        if self._fd is None:
            raise ValueError("the level pipe is closed")
        line = encode(level)
        written = os.write(self._fd, line)
        if written != len(line):
            raise BlockingIOError(f"the level pipe took {written} of the level's {len(line)} bytes")

    def close(self) -> None:
        """Close the launcher's end: the binary reads end-of-file and exits. Again, it does nothing."""
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)


@dataclass(frozen=True, slots=True)
class OpenPopup:
    """An open Which-key popup: the pipe the launcher sends it levels on (closed as the chord ends, which closes the
    popup) and its overlay, with the float package's run-after-close path hooked to its close after the float host's
    own, so the float's patches are undone before anything runs."""

    pipe: LevelPipe
    window: KittyWindow
    after: RunAfterClose

    def run_after_close(
        self, action: str, act: Callable[[KittyWindow], object], *, gone: Callable[[], None] | None = None
    ) -> None:
        """Close the overlay, then `act` on the Target window once kitty has removed it, on a later tick of kitty's
        main loop, what it raises shown in kitty's error window; should the Target window have closed by then, kitty's
        error window names `action` and `gone`, when given, is called in place of `act` (RunAfterClose.run). The
        overlay is still open: the launcher's hook on it ends the chord as kitty removes it unasked, so no leaf or
        kitty shortcut of that chord comes."""
        self.after.run(self.window, f"`{action}`", act, gone=gone)

    def fail(self, message: str) -> None:
        """Close the overlay, then show `message` in kitty's error window once kitty has removed it, on a later tick of
        kitty's main loop, so the error never opens over the dying popup (RunAfterClose.fail). Heard from the overlay
        while kitty still holds it (a refusal: kitty parses a program's last output before it removes its window), or
        from its close watchers once kitty removed it unasked (its binary exited), with nothing left to close."""
        self.after.fail(self.window, message)


def exited_message(binary: Path) -> str:
    """What kitty's error window says when the popup's binary `binary` exited (crashed, killed, or ended early) before
    the Leader chord ended, or a level could not be sent because it had gone: its path and INSTALL."""
    return (
        f"{binary} exited before the Leader chord ended, closing the Which-key popup; the chord ended with nothing run."
        f" Chords still run. If the popup closes on every pause, install it again:\n\n    {INSTALL}"
    )


def pipe_full_message(binary: Path) -> str:
    """What kitty's error window says when the popup's binary `binary` stopped reading the levels sent to it: the level
    pipe full, the popup closed rather than waited on, its path and INSTALL."""
    return (
        f"{binary} stopped reading the levels the launcher sends it: its level pipe is full. The launcher closed the"
        f" Which-key popup rather than wait, and the chord ended with nothing run. If it happens again, install it"
        f" again:\n\n    {INSTALL}"
    )


def refusal_message(binary: Path, refusal: Refusal) -> str:
    """What kitty's error window says for the popup's binary `binary` refusing a level: for another message version,
    both versions, its path and the command that installs it again; otherwise why it refused, in its words."""
    match refusal:
        case OtherVersion():
            return from_another_build(binary, refusal.why())
        case Refused(error=error):
            return f"{binary} refused the level the launcher sent it: {error}"
        case Unreadable(text=text):
            return f"{binary} refused the level the launcher sent it, in a report the launcher cannot read: {text!r}"


@dataclass(frozen=True, slots=True)
class _Reports:
    """Hears, on the popup's overlay, the binary's reports (REPORT_VAR, read_report): a refused level's goes to
    `refused` as what kitty's error window says; a trace report to the chord's `trace`, dropped when the trace is off
    or its stamps unreadable; every other user var is dropped."""

    binary: Path
    refused: Callable[[str], None]
    trace: ChordTrace | None

    def on_user_var(self, _overlay: KittyWindow, key: str, value: str | None) -> None:
        if key != REPORT_VAR or value is None:
            return
        match read_report(value):
            case TraceReport() as report:
                if self.trace is not None:
                    self.trace.reported(report)
            case UnreadableTrace():
                pass  # a diagnostic costs the line its binary's stamps, never the chord
            case refusal:
                self.refused(refusal_message(self.binary, refusal))


@dataclass(frozen=True, slots=True)
class PopupWorld:
    """What opening a popup uses of the running kitty, loaded as the wait ends."""

    internals: KittyInternals
    no_fork: Callable[[int], AbstractContextManager[None]]
    """Entered around the overlay's launch, given the pipe's read end: kitty starts the binary without forking itself,
    the read end as its pipe fd (spawn.NoFork.launching)."""


@dataclass(frozen=True, slots=True)
class Popups:
    """How the launcher shows the Which-key popup: the wait's timer, the binary, and the world an open uses."""

    timer: Timer
    binary: Path
    world: Callable[[], PopupWorld]

    def ready(
        self, boss: FloatBoss, target_window_id: int, error_title: str, trace: ChordTrace | None
    ) -> Opening | NotInstalled | None:
        """The popup about to open over window `target_window_id`, its float's failures shown under `error_title`;
        NotInstalled while the binary is not installed; None while the tab floats something, which wins over a
        missing binary (no popup, no error). Neither loads kitty's float internals or opens anything.

        Raises KittyInternalsMissing when kitty lacks what the float or the no-fork launch relies on, before
        anything opens.

        The open stamps `trace`, the chord's, unless None (the trace off).
        """
        claimed = claim_unfloated(boss, target_window_id, KIND)
        if claimed is None:
            return None
        report = not_installed(self.binary)
        if report is not None:
            return NotInstalled(report)
        return Opening(boss, claimed, self.binary, self.world(), error_title, trace)


@dataclass(frozen=True, slots=True)
class NotInstalled:
    """The popup's binary is not installed (Popups.ready): what kitty's error window says, its path and the command
    that installs it (kitty_float.spawn.not_installed)."""

    report: str


@dataclass(frozen=True, slots=True)
class Opening:
    """A popup about to open over a claimed window (Popups.ready)."""

    boss: FloatBoss
    claimed: Claim
    binary: Path
    world: PopupWorld
    error_title: str
    trace: ChordTrace | None
    """The chord's trace, which the open stamps; None while the trace is off."""

    def open(self, level: Level, refused: Callable[[str], None]) -> OpenPopup:
        """Open the popup showing `level`: the pipe made and the level written, then the binary launched in a float
        with the pipe's read end, which kitty's process then closes. The open popup: the pipe's launcher end, which
        closes the popup, and its overlay, which a leaf's or a kitty shortcut's run closes (OpenPopup.run_after_close).
        Should the binary refuse a level, `refused` is called, while the overlay is still open, with what kitty's error
        window says.

        Raises what the write raises (LevelPipe.send) and what the launch raises, with no fd left open.
        """
        read, write = os.pipe()  # both close-on-exec: no program kitty forks later holds an end
        pipe = LevelPipe(write)
        try:
            pipe.send(level)
            command = self._command()
            with self.world.no_fork(read):
                window = open_float(
                    self.boss,
                    self.claimed,
                    command,
                    self.world.internals,
                    self.error_title,
                    on_user_var=_Reports(self.binary, refused, self.trace).on_user_var,
                )
        except BaseException:
            pipe.close()
            raise
        finally:
            os.close(read)
        if self.trace is not None:
            self.trace.opened()
        after = RunAfterClose(self.boss, self.claimed.pane.id, self.error_title, self.world.internals.later)
        window.actions_on_close.append(after.on_close)  # after the float host's own (Float.install)
        return OpenPopup(pipe, window, after)

    def _command(self) -> list[str]:
        """The binary's command line. Traced, the launcher's stamp of asking kitty for the overlay, taken now, goes on
        it."""
        if self.trace is None:
            return [str(self.binary)]
        return [str(self.binary), f"--trace={self.trace.asked()}"]


def load_popups() -> Popups:
    """The running kitty's popups: its main-loop timer, checked now, and the world an open loads as the wait ends.
    Raises KittyInternalsMissing naming a timer function kitty lacks."""
    fast_data_types = kitty_module("kitty.fast_data_types", _RELIED_ON_BY)
    for name in ("add_timer", "remove_timer"):
        kitty_attribute(fast_data_types, name, _RELIED_ON_BY)
    return Popups(cast("Timer", fast_data_types), BINARY, _kitty_world)


def _kitty_world() -> PopupWorld:
    return PopupWorld(load_internals(), load_no_fork().launching)

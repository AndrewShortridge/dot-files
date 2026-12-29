"""A float's program started without forking kitty: posix_spawn, for the 16 ms from key press to first frame.

kitty 0.51.1 starts every window's program by forking its whole process (child.py
`Child.fork` calls the C `fast_data_types.spawn`, child.c:150); the forked child
waits for kitty's "ready" and only then execs. kitty then moves it into a systemd
scope (child.py:737) before it lays the window out. Measured in a private kitty
of about 170 MB: the fork to the program's first output 18 ms and the scope
call 1.5-4.5 ms, more than the Picker's whole 16 ms (docs/adr/0003).

While `NoFork.launching` is entered, around exactly one launch on kitty's main
thread, kitty's `spawn` is os.posix_spawn (about 2 ms) and its scope call runs
SCOPE_DELAY_S later, off the first frame's path; both are kitty's own again on
exit, also when the launch raises. kitty looks both up on its module at call
time, so swapping the module's attributes is enough.

The program starts as kitty's forked child would: a session leader (setsid)
with the pty as its controlling terminal and as stdin, stdout and stderr,
kitty's handled signals and SIGPIPE and SIGXFSZ at their defaults, none
blocked, every other fd closed. Not copied from kitty: the window's cwd
(posix_spawn cannot chdir; the program inherits kitty's), stdin data and
`pass_fds` (a float's launch has neither), and `forward_stdio` (the program's
output stays in its pty).

The program starts before kitty has laid its window out, so it gets one more
fd, READY_FD, named in its environment (READY_ENV, as systemd's LISTEN_FDS
names its fds): it reads that to end-of-file before it reads its size. Its
write end closes as `launching` exits, once the float host has installed the
float and kitty has sized the window as the box.

A launcher that talks to its program while the float is open (the Which-key
popup's levels) hands `launching` the read end of its own pipe: the program
gets it as PIPE_FD, named in its environment (PIPE_ENV), and every later fd
closed. The launcher keeps the write end, so the program reads to end-of-file
once the launcher closes it. Without one, the program gets no fd past READY_FD.

While `NoFork.starting_session_windows` is entered, around one tab of a
Session that pickers.session_load adds, every window's program starts the same
way through a system Python running SESSION_WINDOW, which does the rest of what
kitty's forked child does: it waits for kitty's own ready pipe (kitty closes it
once the window is sized and its restored scrollback written), changes to the
window's cwd (or stays put, or goes to `/`, as kitty does), resets SIGPIPE and
SIGXFSZ, which Python ignores, and execs the program with kitty's argv and
environment, or kitty's hold kitten when it cannot. A window kitty hands stdin
data, extra fds or forwarded stdio starts through kitty's fork as before.

The float programs this checkout builds, `kitty-picker` and `kitty-which-key`, are looked for in INSTALL_DIR, where
INSTALL puts both; a launcher checks one is installed before it starts anything (the Pickers' not_installed; the
Which-key popup's own one-stat lookup, leader_chord.popup), and kitty's error window names the binary's path and
INSTALL while it is not (not_installed_message).
"""

from __future__ import annotations

import fcntl
import os
import shutil
import signal
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Final, Protocol, TypeVar, cast

from kitty_float.host import AddTimer, KittyInternalsMissing, kitty_attribute, kitty_module

_T = TypeVar("_T")


READY_FD: Final = 3
"""The program's fd that reaches end-of-file once kitty has sized its window as the box."""
READY_ENV: Final = "KITTY_FLOAT_READY_FD"
"""The program's environment variable naming READY_FD, set only when it was started without forking kitty."""
PIPE_FD: Final = 4
"""The program's fd reading what its launcher sends while the float is open, when the launcher hands one."""
PIPE_ENV: Final = "KITTY_FLOAT_PIPE_FD"
"""The program's environment variable naming PIPE_FD, set only when the launcher handed a pipe."""
SCOPE_DELAY_S: Final = 0.05
"""How long after the launch kitty moves the program into its systemd scope: well after the first frame (about
5 ms), which the 1.5-4.5 ms call on kitty's main thread would otherwise hold up."""
SESSION_WINDOW: Final = """\
import os, signal, sys
cwd, exe, kitten, *argv = sys.argv[1:]
os.read(3, 1)
os.close(3)
try:
    os.chdir(cwd)
except OSError:
    if not os.access(".", os.X_OK):
        try:
            os.chdir("/")
        except OSError:
            pass
for number in (signal.SIGPIPE, signal.SIGXFSZ):
    signal.signal(number, signal.SIG_DFL)
try:
    os.execvp(exe, argv)
except OSError as error:
    os.write(2, f"Failed to launch child: {exe}\\nWith error: {error.strerror}\\n".encode())
try:
    os.execlp(kitten, "kitten", "__hold_till_enter__")
except OSError:
    os._exit(1)
"""
"""What a Session window's Python runs (`-c`, then cwd, exe, kitten_exe and argv): kitty's forked child from its
wait for "ready" on fd 3 (child.c:225-250 at kitty 0.51.1)."""
SESSION_PYTHON_PATH: Final = os.defpath
"""Where the Python that starts Session windows is looked up: the system's, never a user's or kitty's own."""
INSTALL_DIR_IN_HOME: Final = Path(".local", "bin")
"""Where INSTALL puts the float programs, under a home."""
INSTALL_DIR: Final = Path.home() / INSTALL_DIR_IN_HOME
"""Where INSTALL puts the float programs this checkout builds; not looked up on PATH, which kitty may start without
~/.local/bin."""
INSTALL: Final = "cargo install --path ~/.config/kitty/crates/kitty_picker --root ~/.local"
"""The one command that installs both float programs, kitty-picker and kitty-which-key (one package,
crates/kitty_picker)."""
_RELIED_ON_BY: Final = "kitty_float's no-fork launch (scripts/kitty_float/spawn.py)"
_SPAWN_PARAMETERS: Final = (
    "exe",
    "cwd",
    "argv",
    "env",
    "master",
    "slave",
    "stdin_read_fd",
    "stdin_write_fd",
    "ready_read_fd",
    "ready_write_fd",
    "handled_signals",
    "kitten_exe",
    "forward_stdio",
    "pass_fds",
)
"""kitty.fast_data_types.spawn's parameters, in the order Child.fork passes them (child.py:708)."""

MoveIntoScope = Callable[[int, str, str], None]
"""kitty.fast_data_types.systemd_move_pid_into_new_scope(pid, scope name, description)."""


class SpawnModule(Protocol):
    """The part of kitty.fast_data_types the no-fork launch swaps and uses."""

    spawn: Callable[..., int]
    systemd_move_pid_into_new_scope: MoveIntoScope
    add_timer: AddTimer


class PosixSpawn(Protocol):
    """os.posix_spawn, as the no-fork launch calls it."""

    def __call__(
        self,
        path: str,
        argv: list[str],
        env: Mapping[str, str],
        /,
        *,
        file_actions: Sequence[tuple[int | str, ...]],
        setsid: bool,
        setsigdef: Sequence[int],
        setsigmask: Sequence[int],
    ) -> int: ...


@dataclass(frozen=True, slots=True)
class NoFork:
    """kitty's spawn and systemd scope call, and what replaces them while `launching` or `starting_session_windows`
    is entered (load_no_fork)."""

    kitty: SpawnModule
    posix_spawn: PosixSpawn
    closefrom: int
    """os.POSIX_SPAWN_CLOSEFROM, which kitty's Python has and older ones may not."""

    @contextmanager
    def launching(self, pipe: int | None = None) -> Generator[None]:
        """While entered, kitty starts a window's program with posix_spawn and moves it into its systemd scope
        SCOPE_DELAY_S later; on exit, both are kitty's own again and the program's READY_FD is at end-of-file.
        Given the read end of a launcher's `pipe`, the program gets it as PIPE_FD; the caller keeps and closes it.
        Enter it around exactly one launch, on kitty's main thread."""
        ready_read, ready_write = os.pipe()
        try:
            with self._swapped(partial(self._spawn, ready_read, pipe)):
                yield
        finally:
            os.close(ready_read)
            os.close(ready_write)

    @contextmanager
    def starting_session_windows(self, python: str) -> Generator[None]:
        """While entered, kitty starts each window's program through `python` running SESSION_WINDOW, with
        posix_spawn, and moves it into its systemd scope SCOPE_DELAY_S later; a window kitty hands stdin data, extra
        fds or forwarded stdio forks kitty as before. On exit, both are kitty's own again. Enter it around one tab's
        launches, on kitty's main thread."""
        with self._swapped(partial(self._spawn_session_window, self.kitty.spawn, python)):
            yield

    @contextmanager
    def _swapped(self, spawn: Callable[..., int]) -> Generator[None]:
        """While entered, kitty's spawn is `spawn` and its scope call runs SCOPE_DELAY_S later."""
        kitty = self.kitty
        kitty_spawn, move_into_scope = kitty.spawn, kitty.systemd_move_pid_into_new_scope
        kitty.spawn = spawn
        kitty.systemd_move_pid_into_new_scope = partial(self._move_later, move_into_scope)
        try:
            yield
        finally:
            kitty.spawn, kitty.systemd_move_pid_into_new_scope = kitty_spawn, move_into_scope

    def _spawn(self, ready: int, pipe: int | None, *args: object) -> int:
        """kitty.fast_data_types.spawn as posix_spawn: the program on the pty `slave`, `ready` as its READY_FD and
        `pipe`, if any, as its PIPE_FD."""
        named = _named(args)
        env = _environment(named)
        env[READY_ENV] = str(READY_FD)
        if pipe is not None:
            env[PIPE_ENV] = str(PIPE_FD)
        argv = list(_items(named, "argv", str))
        return self._start(_one(named, "exe", str), argv, env, named, ready, pipe)

    def _spawn_session_window(self, kitty_spawn: Callable[..., int], python: str, *args: object) -> int:
        """kitty.fast_data_types.spawn as posix_spawn of `python` running SESSION_WINDOW on the pty `slave`, kitty's
        ready pipe as its fd 3; kitty's own `kitty_spawn` when the window takes stdin data, fds or forwarded stdio."""
        named = _named(args)
        if (
            _one(named, "stdin_read_fd", int) > -1
            or _items(named, "pass_fds", int)
            or _one(named, "forward_stdio", int)
        ):
            return kitty_spawn(*args)
        argv = [
            python,
            "-I",
            "-S",
            "-c",
            SESSION_WINDOW,
            _one(named, "cwd", str),
            _one(named, "exe", str),
            _one(named, "kitten_exe", str),
            *_items(named, "argv", str),
        ]
        return self._start(python, argv, _environment(named), named, _one(named, "ready_read_fd", int))

    def _start(
        self,
        path: str,
        argv: list[str],
        env: Mapping[str, str],
        named: Mapping[str, object],
        ready: int,
        pipe: int | None = None,
    ) -> int:
        """posix_spawn `path` as kitty's forked child starts: a session leader on the pty `slave` of kitty's spawn
        call `named`, kitty's handled signals and SIGPIPE and SIGXFSZ at their defaults, none blocked, `ready` as its
        READY_FD, `pipe`, if any, as its PIPE_FD, and every later fd closed."""
        tty = os.ttyname(_one(named, "slave", int))
        sources = (ready,) if pipe is None else (ready, pipe)
        first_free = READY_FD + len(sources)
        # Each handed fd is copied above the fds it is handed as before the dups, so no dup overwrites a later one's
        # source and none is a same-fd dup, whichever of kitty's fds are free (os.pipe takes the lowest free fds).
        lifted: list[int] = []
        try:
            for fd in sources:
                lifted.append(fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, first_free))
            return self.posix_spawn(
                path,
                argv,
                env,
                file_actions=[
                    (os.POSIX_SPAWN_OPEN, 0, tty, os.O_RDWR, 0),
                    (os.POSIX_SPAWN_DUP2, 0, 1),
                    (os.POSIX_SPAWN_DUP2, 0, 2),
                    *((os.POSIX_SPAWN_DUP2, fd, READY_FD + index) for index, fd in enumerate(lifted)),
                    (self.closefrom, first_free),
                ],
                setsid=True,
                setsigdef=(*_items(named, "handled_signals", int), signal.SIGPIPE, signal.SIGXFSZ),
                setsigmask=(),
            )
        finally:
            for fd in lifted:
                os.close(fd)

    def _move_later(self, move_into_scope: MoveIntoScope, pid: int, scope: str, description: str) -> None:
        """kitty.fast_data_types.systemd_move_pid_into_new_scope, SCOPE_DELAY_S later."""

        def move(_timer_id: int | None) -> None:
            # kitty passes on NotImplementedError (no systemd) too; an OSError is mostly the program having exited.
            with suppress(NotImplementedError, OSError):
                move_into_scope(pid, scope, description)

        self.kitty.add_timer(move, SCOPE_DELAY_S, False)


def not_installed(binary: Path) -> str | None:
    """What kitty's error window says while `binary` is not an executable file: its path and INSTALL; None once it
    is."""
    if os.access(binary, os.X_OK):
        return None
    return not_installed_message(binary)


def not_installed_message(binary: Path) -> str:
    """What kitty's error window says while `binary` is not installed: its path and INSTALL."""
    return f"{binary} is not installed. Install it with:\n\n    {INSTALL}"


def from_another_build(binary: Path, why: str) -> str:
    """What kitty's error window says when `binary` is installed from another build than the code that started it:
    `why`, its path and INSTALL."""
    return f"{why}\n\n{binary} is from another build than this launcher. Install it again with:\n\n    {INSTALL}"


def session_python() -> str | None:
    """The system Python that starts Session windows (SESSION_PYTHON_PATH); None when there is none."""
    return shutil.which("python3", path=SESSION_PYTHON_PATH)


def load_no_fork() -> NoFork:
    """The no-fork launch over the running kitty; raises KittyInternalsMissing naming the first internal missing."""
    fast_data_types = kitty_module("kitty.fast_data_types", _RELIED_ON_BY)
    for name in ("spawn", "systemd_move_pid_into_new_scope", "add_timer"):
        kitty_attribute(fast_data_types, name, _RELIED_ON_BY)
    closefrom: object = getattr(os, "POSIX_SPAWN_CLOSEFROM", None)
    if not isinstance(closefrom, int):
        raise KittyInternalsMissing("os.POSIX_SPAWN_CLOSEFROM", _RELIED_ON_BY)
    return NoFork(cast("SpawnModule", fast_data_types), os.posix_spawn, closefrom)


def _named(args: Sequence[object]) -> dict[str, object]:
    """kitty's spawn call `args` by parameter name; raises KittyInternalsMissing when kitty passes other parameters."""
    if len(args) != len(_SPAWN_PARAMETERS):
        raise KittyInternalsMissing(f"kitty.fast_data_types.spawn({', '.join(_SPAWN_PARAMETERS)})", _RELIED_ON_BY)
    return dict(zip(_SPAWN_PARAMETERS, args, strict=True))


def _environment(named: Mapping[str, object]) -> dict[str, str]:
    """The program's environment in kitty's spawn call `named`, from its `NAME=value` entries."""
    return {key: value for key, _, value in (entry.partition("=") for entry in _items(named, "env", str))}


def _one(named: Mapping[str, object], name: str, kind: type[_T]) -> _T:
    """Argument `name` of kitty's spawn call, a `kind`; raises KittyInternalsMissing when it is not."""
    value = named[name]
    if not isinstance(value, kind):
        raise KittyInternalsMissing(f"kitty.fast_data_types.spawn({name}: {kind.__name__})", _RELIED_ON_BY)
    return value


def _items(named: Mapping[str, object], name: str, kind: type[_T]) -> tuple[_T, ...]:
    """Argument `name` of kitty's spawn call, a tuple of `kind`; raises KittyInternalsMissing when it is not."""
    value = named[name]
    if not isinstance(value, tuple):
        raise KittyInternalsMissing(f"kitty.fast_data_types.spawn({name}: tuple)", _RELIED_ON_BY)
    items = cast("Sequence[object]", value)  # basedpyright narrows to tuple[Unknown, ...]
    kept = tuple(item for item in items if isinstance(item, kind))
    if len(kept) != len(items):
        raise KittyInternalsMissing(f"kitty.fast_data_types.spawn({name}: tuple[{kind.__name__}, ...])", _RELIED_ON_BY)
    return kept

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
"""

from __future__ import annotations

import os
import signal
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from functools import partial
from typing import Final, Protocol, TypeVar, cast

from kitty_float.host import AddTimer, KittyInternalsMissing, kitty_attribute, kitty_module

_T = TypeVar("_T")


READY_FD: Final = 3
"""The program's fd that reaches end-of-file once kitty has sized its window as the box."""
READY_ENV: Final = "KITTY_FLOAT_READY_FD"
"""The program's environment variable naming READY_FD, set only when it was started without forking kitty."""
SCOPE_DELAY_S: Final = 0.05
"""How long after the launch kitty moves the program into its systemd scope: well after the first frame (about
5 ms), which the 1.5-4.5 ms call on kitty's main thread would otherwise hold up."""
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
    """kitty's spawn and systemd scope call, and what replaces them while `launching` is entered (load_no_fork)."""

    kitty: SpawnModule
    posix_spawn: PosixSpawn
    closefrom: int
    """os.POSIX_SPAWN_CLOSEFROM, which kitty's Python has and older ones may not."""

    @contextmanager
    def launching(self) -> Generator[None]:
        """While entered, kitty starts a window's program with posix_spawn and moves it into its systemd scope
        SCOPE_DELAY_S later; on exit, both are kitty's own again and the program's READY_FD is at end-of-file.
        Enter it around exactly one launch, on kitty's main thread."""
        kitty = self.kitty
        spawn, move_into_scope = kitty.spawn, kitty.systemd_move_pid_into_new_scope
        ready_read, ready_write = os.pipe()
        kitty.spawn = partial(self._spawn, ready_read)
        kitty.systemd_move_pid_into_new_scope = partial(self._move_later, move_into_scope)
        try:
            yield
        finally:
            kitty.spawn, kitty.systemd_move_pid_into_new_scope = spawn, move_into_scope
            os.close(ready_read)
            os.close(ready_write)

    def _spawn(self, ready: int, *args: object) -> int:
        """kitty.fast_data_types.spawn as posix_spawn: the program on the pty `slave`, `ready` as its READY_FD."""
        if len(args) != len(_SPAWN_PARAMETERS):
            raise KittyInternalsMissing(f"kitty.fast_data_types.spawn({', '.join(_SPAWN_PARAMETERS)})", _RELIED_ON_BY)
        named: dict[str, object] = dict(zip(_SPAWN_PARAMETERS, args, strict=True))
        env = {key: value for key, _, value in (entry.partition("=") for entry in _items(named, "env", str))}
        env[READY_ENV] = str(READY_FD)
        tty = os.ttyname(_one(named, "slave", int))
        return self.posix_spawn(
            _one(named, "exe", str),
            list(_items(named, "argv", str)),
            env,
            file_actions=[
                (os.POSIX_SPAWN_OPEN, 0, tty, os.O_RDWR, 0),
                (os.POSIX_SPAWN_DUP2, 0, 1),
                (os.POSIX_SPAWN_DUP2, 0, 2),
                (os.POSIX_SPAWN_DUP2, ready, READY_FD),
                (self.closefrom, READY_FD + 1),
            ],
            setsid=True,
            setsigdef=(*_items(named, "handled_signals", int), signal.SIGPIPE, signal.SIGXFSZ),
            setsigmask=(),
        )

    def _move_later(self, move_into_scope: MoveIntoScope, pid: int, scope: str, description: str) -> None:
        """kitty.fast_data_types.systemd_move_pid_into_new_scope, SCOPE_DELAY_S later."""

        def move(_timer_id: int | None) -> None:
            # kitty passes on NotImplementedError (no systemd) too; an OSError is mostly the program having exited.
            with suppress(NotImplementedError, OSError):
                move_into_scope(pid, scope, description)

        self.kitty.add_timer(move, SCOPE_DELAY_S, False)


def load_no_fork() -> NoFork:
    """The no-fork launch over the running kitty; raises KittyInternalsMissing naming the first internal missing."""
    fast_data_types = kitty_module("kitty.fast_data_types", _RELIED_ON_BY)
    for name in ("spawn", "systemd_move_pid_into_new_scope", "add_timer"):
        kitty_attribute(fast_data_types, name, _RELIED_ON_BY)
    closefrom: object = getattr(os, "POSIX_SPAWN_CLOSEFROM", None)
    if not isinstance(closefrom, int):
        raise KittyInternalsMissing("os.POSIX_SPAWN_CLOSEFROM", _RELIED_ON_BY)
    return NoFork(cast("SpawnModule", fast_data_types), os.posix_spawn, closefrom)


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

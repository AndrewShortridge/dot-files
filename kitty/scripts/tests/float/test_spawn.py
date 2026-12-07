"""The launch without forking kitty, over a fake kitty.fast_data_types and a fake os.posix_spawn.

The test Python's posix_spawn has neither `setsid` nor POSIX_SPAWN_CLOSEFROM,
so a real start is left to the live Picker tests; these check what kitty's
spawn call turns into, the program's ready fd, and kitty's own calls coming back.
"""

from __future__ import annotations

import os
import signal
import unittest
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from kitty_float.host import KittyInternalsMissing
from kitty_float.spawn import READY_ENV, READY_FD, SCOPE_DELAY_S, NoFork

CLOSEFROM = 3
"""os.POSIX_SPAWN_CLOSEFROM in kitty's Python 3.14."""
PID = 4242


@dataclass
class FakeFastDataTypes:
    """kitty.fast_data_types: its own spawn forks (records the call), its scope call records the move."""

    forked: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])
    moved: list[tuple[int, str, str]] = field(default_factory=list[tuple[int, str, str]])
    timers: list[tuple[Callable[[int | None], None], float]] = field(
        default_factory=list[tuple[Callable[[int | None], None], float]]
    )
    scope_failure: Exception | None = None
    spawn: Callable[..., int] = field(init=False)
    systemd_move_pid_into_new_scope: Callable[[int, str, str], None] = field(init=False)

    def __post_init__(self) -> None:
        self.spawn = self._fork
        self.systemd_move_pid_into_new_scope = self._move

    def _fork(self, *args: object) -> int:
        self.forked.append(args)
        return 1

    def _move(self, pid: int, scope: str, description: str) -> None:
        if self.scope_failure is not None:
            raise self.scope_failure
        self.moved.append((pid, scope, description))

    def add_timer(self, callback: Callable[[int | None], None], interval: float, repeats: bool, /) -> int:
        assert not repeats
        self.timers.append((callback, interval))
        return len(self.timers)

    def fire_timers(self) -> None:
        while self.timers:
            callback, _interval = self.timers.pop(0)
            callback(None)


@dataclass(frozen=True, slots=True)
class Spawned:
    path: str
    argv: list[str]
    env: Mapping[str, str]
    file_actions: Sequence[tuple[int | str, ...]]
    setsid: bool
    setsigdef: Sequence[int]
    setsigmask: Sequence[int]


class FakePosixSpawn:
    """os.posix_spawn: records each call, and keeps the program's READY_FD open as the program would."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.case = case
        self.calls: list[Spawned] = []
        self.ready: list[int] = []
        """The program's READY_FD, one per call: a copy of what the file actions put there."""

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
    ) -> int:
        self.calls.append(Spawned(path, argv, env, file_actions, setsid, setsigdef, setsigmask))
        for action in file_actions:
            match action:
                case (os.POSIX_SPAWN_DUP2, int(source), int(target)) if target == READY_FD:
                    ready = os.dup(source)
                    self.case.addCleanup(os.close, ready)
                    os.set_blocking(ready, False)
                    self.ready.append(ready)
                case _:
                    pass
        return PID


class Pty:
    def __init__(self, case: unittest.TestCase) -> None:
        self.master, self.slave = os.openpty()
        case.addCleanup(os.close, self.master)
        case.addCleanup(os.close, self.slave)


def spawn_args(slave: int, *, env: tuple[str, ...] = ("HOME=/home/u", "OPTS=a=b")) -> tuple[object, ...]:
    """kitty's spawn call as Child.fork makes it for `/bin/prog rows.json` on the pty `slave`."""
    return (
        "/bin/prog",
        "/home/u",
        ("/bin/prog", "rows.json"),
        env,
        -1,  # master: kitty's end of the pty
        slave,
        -1,
        -1,
        7,  # kitty's own ready pipe, which the no-fork launch does not use
        8,
        (int(signal.SIGINT), int(signal.SIGTERM)),
        "/usr/bin/kitten",
        False,
        (),
    )


class LaunchingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty = FakeFastDataTypes()
        self.posix_spawn = FakePosixSpawn(self)
        self.no_fork = NoFork(self.kitty, self.posix_spawn, CLOSEFROM)
        self.pty = Pty(self)

    def test_kittys_spawn_starts_the_program_as_kittys_child_would_without_forking(self) -> None:
        with self.no_fork.launching():
            pid = self.kitty.spawn(*spawn_args(self.pty.slave))
        self.assertEqual((pid, self.kitty.forked), (PID, []))
        (spawned,) = self.posix_spawn.calls
        self.assertEqual((spawned.path, spawned.argv), ("/bin/prog", ["/bin/prog", "rows.json"]))
        self.assertEqual(spawned.env, {"HOME": "/home/u", "OPTS": "a=b", READY_ENV: str(READY_FD)})
        open_tty, *dups, closefrom = spawned.file_actions
        self.assertEqual(open_tty, (os.POSIX_SPAWN_OPEN, 0, os.ttyname(self.pty.slave), os.O_RDWR, 0))
        self.assertEqual([action[2] for action in dups], [1, 2, READY_FD], "stdout and stderr, then the ready fd")
        self.assertEqual(closefrom, (CLOSEFROM, READY_FD + 1))
        self.assertTrue(spawned.setsid, "a session leader, so the pty it opens is its controlling terminal")
        expected_defaults = {signal.SIGINT, signal.SIGTERM, signal.SIGPIPE, signal.SIGXFSZ}
        self.assertEqual(set(spawned.setsigdef), expected_defaults)
        self.assertEqual(tuple(spawned.setsigmask), ())

    def test_the_programs_ready_fd_reaches_end_of_file_once_the_launch_is_done(self) -> None:
        with self.no_fork.launching():
            self.kitty.spawn(*spawn_args(self.pty.slave))
            (ready,) = self.posix_spawn.ready
            with self.assertRaises(BlockingIOError, msg="kitty is still laying the window out"):
                os.read(ready, 1)
        self.assertEqual(os.read(ready, 1), b"")

    def test_kittys_own_spawn_and_scope_call_come_back_also_when_the_launch_fails(self) -> None:
        spawn, move = self.kitty.spawn, self.kitty.systemd_move_pid_into_new_scope
        with self.assertRaises(RuntimeError), self.no_fork.launching():
            raise RuntimeError("kitty launched no overlay")
        self.assertEqual((self.kitty.spawn, self.kitty.systemd_move_pid_into_new_scope), (spawn, move))
        self.kitty.spawn(*spawn_args(self.pty.slave))
        self.assertEqual((len(self.kitty.forked), self.posix_spawn.calls), (1, []), "kitty forks again")

    def test_the_scope_move_runs_later_off_the_first_frames_path(self) -> None:
        with self.no_fork.launching():
            self.kitty.systemd_move_pid_into_new_scope(PID, "kitty-1-2.scope", "kitty child")
        self.assertEqual(self.kitty.moved, [])
        self.assertEqual([interval for _callback, interval in self.kitty.timers], [SCOPE_DELAY_S])
        self.kitty.fire_timers()
        self.assertEqual(self.kitty.moved, [(PID, "kitty-1-2.scope", "kitty child")])

    def test_a_program_gone_before_its_scope_move_is_no_error(self) -> None:
        self.kitty.scope_failure = ProcessLookupError("no such process")
        with self.no_fork.launching():
            self.kitty.systemd_move_pid_into_new_scope(PID, "kitty-1-2.scope", "kitty child")
        self.kitty.fire_timers()
        self.assertEqual(self.kitty.moved, [])

    def test_a_changed_spawn_call_names_what_the_launch_relies_on(self) -> None:
        bytes_env = list(spawn_args(self.pty.slave))
        bytes_env[3] = (b"HOME=/home/u",)
        with self.no_fork.launching():
            with self.assertRaisesRegex(KittyInternalsMissing, r"kitty\.fast_data_types\.spawn\(exe, cwd, argv"):
                self.kitty.spawn(*spawn_args(self.pty.slave)[:-1])
            with self.assertRaisesRegex(KittyInternalsMissing, r"spawn\(env: tuple\[str, \.\.\.\]\)"):
                self.kitty.spawn(*bytes_env)
        self.assertEqual(self.posix_spawn.calls, [])


if __name__ == "__main__":
    unittest.main()

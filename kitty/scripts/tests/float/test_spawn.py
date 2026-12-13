"""The launch without forking kitty, over a fake kitty.fast_data_types and a fake os.posix_spawn, and the Python a
Session window starts through, run for real.

The test Python's posix_spawn has neither `setsid` nor POSIX_SPAWN_CLOSEFROM,
so a real start is left to the live Picker tests; these check what kitty's
spawn call turns into, the program's ready fd, and kitty's own calls coming back.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from kitty_float.host import KittyInternalsMissing
from kitty_float.spawn import READY_ENV, READY_FD, SCOPE_DELAY_S, SESSION_WINDOW, NoFork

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


def spawn_args(
    slave: int,
    *,
    ready_read_fd: int = 7,
    stdin_read_fd: int = -1,
    forward_stdio: bool = False,
    pass_fds: tuple[int, ...] = (),
) -> tuple[object, ...]:
    """kitty's spawn call as Child.fork makes it for `/bin/prog rows.json` on the pty `slave`, kitty's own ready pipe
    read from `ready_read_fd`."""
    return (
        "/bin/prog",
        "/home/u",
        ("/bin/prog", "rows.json"),
        ("HOME=/home/u", "OPTS=a=b"),
        -1,  # master: kitty's end of the pty
        slave,
        stdin_read_fd,
        -1,
        ready_read_fd,  # the Picker's launch ignores it; a Session window waits on it
        8,
        (int(signal.SIGINT), int(signal.SIGTERM)),
        "/usr/bin/kitten",
        forward_stdio,
        pass_fds,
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


PYTHON: Final = "/usr/bin/python3"
"""The system Python Session windows start through."""


class StartingSessionWindowsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty = FakeFastDataTypes()
        self.posix_spawn = FakePosixSpawn(self)
        self.no_fork = NoFork(self.kitty, self.posix_spawn, CLOSEFROM)
        self.pty = Pty(self)
        self.ready, ready_write = os.pipe()
        self.addCleanup(os.close, self.ready)
        self.addCleanup(os.close, ready_write)

    def test_a_window_starts_through_python_with_kittys_ready_pipe_argv_and_environment(self) -> None:
        with self.no_fork.starting_session_windows(PYTHON):
            pid = self.kitty.spawn(*spawn_args(self.pty.slave, ready_read_fd=self.ready))
        self.assertEqual((pid, self.kitty.forked), (PID, []))
        (spawned,) = self.posix_spawn.calls
        program = ["/home/u", "/bin/prog", "/usr/bin/kitten", "/bin/prog", "rows.json"]
        self.assertEqual((spawned.path, spawned.argv), (PYTHON, [PYTHON, "-I", "-S", "-c", SESSION_WINDOW, *program]))
        self.assertEqual(spawned.env, {"HOME": "/home/u", "OPTS": "a=b"}, "kitty's environment, as it is")
        open_tty, *dups, closefrom = spawned.file_actions
        self.assertEqual(open_tty, (os.POSIX_SPAWN_OPEN, 0, os.ttyname(self.pty.slave), os.O_RDWR, 0))
        self.assertEqual([action[1:] for action in dups], [(0, 1), (0, 2), (self.ready, READY_FD)])
        self.assertEqual(closefrom, (CLOSEFROM, READY_FD + 1))
        self.assertTrue(spawned.setsid)
        self.assertEqual(set(spawned.setsigdef), {signal.SIGINT, signal.SIGTERM, signal.SIGPIPE, signal.SIGXFSZ})

    def test_a_window_taking_stdin_data_fds_or_forwarded_stdio_forks_kitty_as_before(self) -> None:
        slave, ready = self.pty.slave, self.ready
        cases = {
            "stdin data": spawn_args(slave, ready_read_fd=ready, stdin_read_fd=5),
            "forwarded stdio": spawn_args(slave, ready_read_fd=ready, forward_stdio=True),
            "passed fds": spawn_args(slave, ready_read_fd=ready, pass_fds=(9,)),
        }
        for case, args in cases.items():
            with self.subTest(case):
                with self.no_fork.starting_session_windows(PYTHON):
                    self.assertEqual(self.kitty.spawn(*args), 1)
                self.assertEqual((self.kitty.forked[-1], self.posix_spawn.calls), (args, []))

    def test_kittys_own_spawn_and_scope_call_come_back_and_the_scope_move_runs_later(self) -> None:
        spawn, move = self.kitty.spawn, self.kitty.systemd_move_pid_into_new_scope
        with self.no_fork.starting_session_windows(PYTHON):
            self.kitty.systemd_move_pid_into_new_scope(PID, "kitty-1-2.scope", "kitty child")
        self.assertEqual((self.kitty.spawn, self.kitty.systemd_move_pid_into_new_scope), (spawn, move))
        self.assertEqual(self.kitty.moved, [])
        self.kitty.fire_timers()
        self.assertEqual(self.kitty.moved, [(PID, "kitty-1-2.scope", "kitty child")])


class SessionWindowTest(unittest.TestCase):
    """SESSION_WINDOW run by the test's Python, its fd 3 a pipe the test holds the write end of, as kitty does."""

    def setUp(self) -> None:
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ready_read, self.ready_write = os.pipe()
        self.addCleanup(os.close, self.ready_read)
        self.is_ready = False

    def start(self, cwd: str, exe: str, *argv: str) -> subprocess.Popen[str]:
        """SESSION_WINDOW starting `exe` as `argv` in `cwd`, with kitten /bin/echo, started in self.cwd."""
        python = [sys.executable, "-I", "-S", "-c", SESSION_WINDOW, cwd, exe, "/bin/echo", *argv]
        command = ["/bin/bash", "-c", f'exec "$@" 3<&{self.ready_read}', "bash", *python]
        process = subprocess.Popen(
            command,
            cwd=self.cwd,
            env={"PATH": os.defpath, "KEPT": "as kitty set it"},
            pass_fds=(self.ready_read,),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(process.communicate, timeout=10)
        self.addCleanup(self.mark_ready)  # runs first: a test that failed early leaves no process waiting
        return process

    def mark_ready(self) -> None:
        """kitty marks the window ready: it closes its write end of the ready pipe."""
        if not self.is_ready:
            self.is_ready = True
            os.close(self.ready_write)

    def ready(self, process: subprocess.Popen[str]) -> tuple[str, str]:
        """kitty marks the window ready: the program's output once it has run."""
        self.mark_ready()
        return process.communicate(timeout=10)

    def test_the_program_runs_once_kitty_is_ready_in_its_cwd_with_its_argv0_and_environment(self) -> None:
        workdir = self.cwd / "work"
        workdir.mkdir()
        script = 'printf "%s|%s|%s" "$0" "$(pwd)" "$KEPT"'
        process = self.start(str(workdir), "/bin/sh", "named-sh", "-c", script)
        with self.assertRaises(subprocess.TimeoutExpired, msg="it waits for kitty's ready"):
            process.wait(timeout=0.2)
        self.assertEqual(self.ready(process), (f"named-sh|{workdir}|as kitty set it", ""))

    def test_a_missing_cwd_leaves_the_program_where_it_started(self) -> None:
        process = self.start(str(self.cwd / "gone"), "/bin/sh", "sh", "-c", "pwd")
        self.assertEqual(self.ready(process), (f"{self.cwd}\n", ""))

    def test_the_signals_python_ignores_are_at_their_defaults_again(self) -> None:
        process = self.start(str(self.cwd), "/bin/sh", "sh", "-c", "grep SigIgn /proc/$$/status")
        out, _ = self.ready(process)
        ignored = int(out.split()[1], 16)
        for number in (signal.SIGPIPE, signal.SIGXFSZ):
            self.assertFalse(ignored & 1 << (number - 1), signal.Signals(number).name)

    def test_a_program_that_cannot_start_says_why_and_holds_through_kittys_kitten(self) -> None:
        process = self.start(str(self.cwd), "/missing/prog", "prog")
        out, err = self.ready(process)
        self.assertEqual(out, "__hold_till_enter__\n", "the kitten held the window")
        self.assertEqual(err, "Failed to launch child: /missing/prog\nWith error: No such file or directory\n")


if __name__ == "__main__":
    unittest.main()

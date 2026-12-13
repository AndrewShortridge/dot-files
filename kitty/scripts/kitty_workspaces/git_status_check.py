"""Dirty check: one `git status` run in a working tree as a child of kitty's process, never through kitty's fork.

The Repo status store (repo_status_store) starts one per repository through
its Spawner interface; this is the real one. The command is

    git --no-optional-locks -C <work tree> status --porcelain=v2 -z
        --untracked-files=normal --ignore-submodules=dirty

`-C` because posix_spawn cannot chdir; `--no-optional-locks` so the check
never takes the index lock a `git commit` in a shell may need at the same
moment. Any entry in its output makes the repository dirty: staged,
unstaged and untracked changes count, ignored files do not, and nor do
edits inside a submodule's own working tree (a new commit checked out in a
submodule does: the superproject's entry for it changed). Headers, the
records that start with `#` (`# stash N` under `status.showStash`), come
before any entry and are none. No entry and exit status 0 is clean; any
other exit is unknown.

git starts with `os.posix_spawn` (ADR-0003, ADR-0004: forking kitty's whole
process costs about 18 ms), measured 0.55-0.62 ms median and 1.1-1.4 ms at
worst on kitty's main thread (kitty 0.51.1, 3×20 spawns); `start` as a
whole 0.66 ms median, 1.0 ms worst, and a `poll` 13 µs median, 46 µs worst
(Python 3.13, 60 checks, 203 polls, 2026-12-09). It runs in a
process group of its own, stdin and stderr on /dev/null, stdout a pipe
whose read end the store polls without blocking; SIGPIPE and SIGXFSZ, which
Python ignores, are back at their defaults, no signal is blocked, and every
fd past stderr is closed where the Python has POSIX_SPAWN_CLOSEFROM (kitty's
does; its own fds are close-on-exec anyway). Its environment is kitty's
without git's repository-local variables (`git rev-parse --local-env-vars`),
so a GIT_DIR kitty inherited cannot point the check elsewhere.

`poll` reads what git has written so far: the first byte of an entry means
dirty at once, even while git still runs, and the store then kills it; a
check is never left blocked on a full pipe. A header split across reads is
carried to the next. At end of file it waits for git's exit status. kitty
reaps every child of its process on its own I/O thread, so this module never
waits on one: the status comes through an exit watch (WatchExit,
kitty_objects.exit_watch). The watch is registered right after the spawn,
as kitty's own `Boss.run_background_process` registers its children, and
like it accepts one race: a git that exits within the microseconds before
the watch is registered is reaped unannounced, and its check never ends on
its own: the store kills it at its timeout (repo_status_store.CHECK_TIMEOUT_S)
and shows "unknown", then rests the repository for its back-off.
"""

from __future__ import annotations

import errno
import os
import shutil
import signal
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import Final

from kitty_workspaces.repo_status import Dirty

WatchExit = Callable[[int, Callable[[int], None]], None]
"""Calls `exited(wait_status)` on kitty's main thread once the child `pid` of kitty's process ends: `watch(pid, exited)`."""

_BEFORE_WORK_TREE: Final = ("--no-optional-locks", "-C")
_AFTER_WORK_TREE: Final = ("status", "--porcelain=v2", "-z", "--untracked-files=normal", "--ignore-submodules=dirty")
_REPO_LOCAL_ENV: Final = frozenset(
    {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_CONFIG",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_COUNT",
        "GIT_OBJECT_DIRECTORY",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_IMPLICIT_WORK_TREE",
        "GIT_GRAFT_FILE",
        "GIT_INDEX_FILE",
        "GIT_NO_REPLACE_OBJECTS",
        "GIT_REPLACE_REF_BASE",
        "GIT_PREFIX",
        "GIT_SHALLOW_FILE",
        "GIT_COMMON_DIR",
    }
)
"""`git rev-parse --local-env-vars` of git 2.52: what would point git at another repository than the one asked."""
_READ_BYTES: Final = 256
"""What one `os.read` in `poll` takes of git's output: more than the headers git writes before the first entry."""
_HEADER: Final = ord("#")
"""The first byte of a header record; an entry starts with `1`, `2`, `u`, `?` or `!`."""


class GitStatusCheck:
    """One running `git status`, owned by the Repo status entry that started it."""

    __slots__ = ("_fd", "_in_header", "_pid", "_status")

    def __init__(self, pid: int, fd: int) -> None:
        self._pid = pid
        self._fd = fd
        """The read end of git's stdout, non-blocking; -1 once closed."""
        self._status: int | None = None
        """git's wait status, once the exit watch told it."""
        self._in_header = False
        """The output read so far ends inside a header, before its NUL."""

    def exited(self, status: int) -> None:
        """The exit watch's call: git ended with wait status `status`."""
        self._status = status

    def poll(self) -> Dirty | None:
        """DIRTY at git's first entry, CLEAN when it exits 0 having written no entry, UNKNOWN on any other end; None
        meanwhile."""
        try:
            while chunk := os.read(self._fd, _READ_BYTES):
                if self._entry_in(chunk):
                    return Dirty.DIRTY
        except BlockingIOError:
            return None
        if self._status is None:
            return None
        return Dirty.CLEAN if self._status == 0 else Dirty.UNKNOWN

    def _entry_in(self, chunk: bytes) -> bool:
        """Whether `chunk`, git's next output, starts an entry; the NUL-terminated headers before it are skipped."""
        at = 0
        while at < len(chunk):
            if self._in_header:
                end = chunk.find(b"\0", at)
                if end < 0:
                    return False
                self._in_header = False
                at = end + 1
            elif chunk[at] == _HEADER:
                self._in_header = True
                at += 1
            else:
                return True
        return False

    def close(self) -> None:
        """Kill git and its process group if it has not ended, and close its pipe; a later result is dropped. Idempotent."""
        if self._status is None:
            with suppress(ProcessLookupError):
                os.killpg(self._pid, signal.SIGKILL)
            self._status = -1
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1


class GitStatusSpawner:
    """Starts dirty checks with the git at `git` (None: no git, every start fails), in `environ` less git's
    repository-local variables, their exits told by `watch_exit`."""

    def __init__(self, watch_exit: WatchExit, git: str | None, environ: Mapping[str, str]) -> None:
        self._watch_exit = watch_exit
        self._git = git
        self._env = {key: value for key, value in environ.items() if key not in _REPO_LOCAL_ENV}
        closefrom: object = getattr(os, "POSIX_SPAWN_CLOSEFROM", None)
        self._close_rest: tuple[tuple[int, int], ...] = ((closefrom, 3),) if isinstance(closefrom, int) else ()

    def start(self, work_tree: str) -> GitStatusCheck:
        """A check of `work_tree`, running; OSError when git cannot start (FileNotFoundError without git)."""
        git = self._git
        if git is None:
            raise FileNotFoundError(errno.ENOENT, "no git on PATH", "git")
        read_fd, write_fd = os.pipe()
        try:
            pid = os.posix_spawn(
                git,
                [git, *_BEFORE_WORK_TREE, work_tree, *_AFTER_WORK_TREE],
                self._env,
                file_actions=[
                    (os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
                    (os.POSIX_SPAWN_DUP2, write_fd, 1),
                    (os.POSIX_SPAWN_OPEN, 2, os.devnull, os.O_WRONLY, 0),
                    *self._close_rest,
                ],
                setpgroup=0,
                setsigmask=(),
                setsigdef=(signal.SIGPIPE, signal.SIGXFSZ),
            )
        except BaseException:
            os.close(read_fd)
            raise
        finally:
            os.close(write_fd)
        os.set_blocking(read_fd, False)
        check = GitStatusCheck(pid, read_fd)
        try:
            self._watch_exit(pid, check.exited)
        except BaseException:
            check.close()
            raise
        return check


def git_on_path(watch_exit: WatchExit) -> GitStatusSpawner:
    """The spawner of this process: the git its PATH finds now, in its environment."""
    return GitStatusSpawner(watch_exit, shutil.which("git"), os.environ)

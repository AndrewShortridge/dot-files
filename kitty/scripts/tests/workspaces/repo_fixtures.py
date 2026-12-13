"""Real temporary git repositories for the Repo status tests, and the processes they run in them.

The repositories are made with the git on PATH under the user's temp dir.
git runs with no global or system config, so the user's settings (signing,
hooks, default branch) never reach these repositories, and with the file
transport allowed, so a submodule can come from a sibling repository. The process helpers
wait for a process named ssh below a test's process and kill everything
below it, read from /proc independently of the code under test.
"""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import time
import unittest
from contextlib import suppress
from pathlib import Path
from typing import Final

from kitty_workspaces.repo_status import Operation, RepoStatus

NO_USER_CONFIG: Final = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
"""The environment variables that keep the user's global and system git settings away."""
_AUTHOR: Final = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}
COMMIT_ENV: Final = {**NO_USER_CONFIG, **_AUTHOR}
"""What `git commit` needs in its environment: none of the user's settings, and an author those settings no longer name."""
_GIT_ENV: Final = {**os.environ, **COMMIT_ENV}


def _shell_git(variables: dict[str, str]) -> str:
    """git as a shell command run with `variables` set."""
    return " ".join([*(f"{key}={value}" for key, value in variables.items()), "git"])


SHELL_GIT: Final = _shell_git(NO_USER_CONFIG)
"""git as a shell command, without the user's settings (rebase.autoStash, rerere, hooks)."""
SHELL_COMMIT: Final = f"{_shell_git(COMMIT_ENV)} commit"
"""`git commit` as a shell command, without the user's settings, as an author those settings no longer name."""


def git(repo: Path, *args: str) -> str:
    """Run `git args` in `repo`; its output, stripped."""
    done = _run_git(repo, args)
    done.check_returncode()
    return done.stdout.strip()


def git_stops(repo: Path, *args: str) -> None:
    """Run `git args` in `repo`, which must stop on a conflict (exit status 1), leaving its operation in progress."""
    done = _run_git(repo, args)
    if done.returncode != 1:
        raise AssertionError(f"git {' '.join(args)} exited {done.returncode}, not 1: {done.stderr.strip()}")


def _run_git(repo: Path, args: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "advice.detachedHead=false", "-c", "protocol.file.allow=always", *args],
        cwd=repo,
        env=_GIT_ENV,
        check=False,
        capture_output=True,
        text=True,
    )


def new_repo(path: Path, branch: str = "main") -> Path:
    """A repository at `path` with one empty commit on `branch`; `path`."""
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", branch)
    git(path, "commit", "-q", "--allow-empty", "-m", "first")
    return path


def short_commit(repo: Path, rev: str = "HEAD") -> str:
    """The commit id `rev` names in `repo` cut to 7 characters, as the Repo facts reader shows it."""
    return git(repo, "rev-parse", rev)[:7]


def conflicting_repo(path: Path) -> Path:
    """A repository at `path` whose branches `main` and `topic` change file `f` apart from one commit, `main` checked out; `path`.

    Rebasing, merging, cherry-picking or reverting the one branch's commit onto the other stops on a conflict.
    """
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    file = path / "f"
    file.write_text("a\n")
    git(path, "add", "f")
    git(path, "commit", "-q", "-m", "base")
    git(path, "switch", "-q", "-c", "topic")
    file.write_text("topic\n")
    git(path, "commit", "-q", "-a", "-m", "topic")
    git(path, "switch", "-q", "main")
    file.write_text("main\n")
    git(path, "commit", "-q", "-a", "-m", "main")
    return path


def stopped_rebase(repo: Path) -> RepoStatus:
    """The Repo status of `conflicting_repo(repo)` while a rebase of `topic` onto `main` is stopped: HEAD detached at `main`'s commit."""
    return RepoStatus(short_commit(repo, "main"), detached=True, operation=Operation.REBASE)


def temp_dir(case: unittest.TestCase) -> Path:
    """A directory removed after `case`, in no repository, its symlinks resolved."""
    scratch = tempfile.TemporaryDirectory(prefix="repo-status-")
    case.addCleanup(scratch.cleanup)
    return Path(scratch.name).resolve()


def is_running(pid: int) -> bool:
    """Whether process `pid` exists and has not ended (a zombie has)."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rpartition(")")[2].split()[0] != "Z"


def wait_for_ssh(pid: int) -> None:
    """Wait until process `pid`, or one below it, is named ssh."""
    deadline = time.monotonic() + 5.0
    while not any(_cmdline(process).startswith(b"ssh\0") for process in _descendants(pid)):
        if time.monotonic() > deadline:
            raise AssertionError("no process named ssh started")
        time.sleep(0.01)


def stop_session(process: subprocess.Popen[bytes]) -> None:
    """Kill `process` and every process below it, those in sessions of their own included."""
    for pid in _descendants(process.pid):
        with suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    if process.stdin is not None:
        process.stdin.close()
    process.wait()


def _descendants(pid: int) -> list[int]:
    """Process `pid` and every process below it, through the children of each of their threads."""
    found = [pid]
    pending = [pid]
    while pending:
        current = pending.pop()
        try:
            threads = os.listdir(f"/proc/{current}/task")
        except OSError:
            continue
        for thread in threads:
            try:
                children = [int(child) for child in Path(f"/proc/{current}/task/{thread}/children").read_text().split()]
            except OSError:
                continue
            found.extend(children)
            pending.extend(children)
    return found


def _cmdline(pid: int) -> bytes:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return b""

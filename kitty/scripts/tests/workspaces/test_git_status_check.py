"""Dirty check: the real `git status`, spawned without forking, against real temporary repositories.

The test process stands in for kitty: it is git's parent, and `ReapingWatch`
reaps the children it watches when the test asks, as kitty's I/O thread
reaps them and tells their status on its main thread.
"""

from __future__ import annotations

import os
import shutil
import signal
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import poll
from kitty_workspaces.git_status_check import GitStatusCheck, GitStatusSpawner
from kitty_workspaces.repo_status import Dirty
from repo_fixtures import NO_USER_CONFIG, git, new_repo, temp_dir

_ENV: Final = {**os.environ, **NO_USER_CONFIG}
"""The test's environment without the user's git settings, as the repositories are made."""
_DEADLINE_S: Final = 10.0


class ReapingWatch:
    """An exit watch that reaps the children it watches when `reap` is called, telling each one's wait status."""

    def __init__(self) -> None:
        self.watched: dict[int, Callable[[int], None]] = {}
        self.statuses: dict[int, int] = {}

    def __call__(self, pid: int, exited: Callable[[int], None]) -> None:
        self.watched[pid] = exited

    def reap(self) -> None:
        for pid, exited in list(self.watched.items()):
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                del self.watched[pid]
                self.statuses[pid] = status
                exited(status)

    def reap_all(self) -> None:
        """Reap until every watched child has ended."""

        def ended() -> bool | None:
            self.reap()
            return True if not self.watched else None

        if poll(ended, _DEADLINE_S, 0.002) is None:
            raise AssertionError(f"children {list(self.watched)} never ended")


class GitStatusCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = temp_dir(self)
        self.repo = new_repo(self.scratch / "repo")
        (self.repo / "tracked").write_text("a\n")
        (self.repo / ".gitignore").write_text("ignored\n")
        git(self.repo, "add", "tracked", ".gitignore")
        git(self.repo, "commit", "-q", "-m", "files")
        self.watch = ReapingWatch()
        self.addCleanup(self.watch.reap_all)
        git_path = shutil.which("git")
        assert git_path is not None, "no git on PATH"
        self.git_path = git_path
        self.spawner = GitStatusSpawner(self.watch, git_path, _ENV)

    def result(self, check: GitStatusCheck) -> Dirty:
        """What `check` gives once it has a result, polled as the store's tick polls it; closed after."""
        outcome = poll(lambda: self.watch.reap() or check.poll(), _DEADLINE_S, 0.002)
        check.close()
        if outcome is None:
            raise AssertionError("the check never gave a result")
        return outcome

    def check(self, work_tree: Path) -> Dirty:
        return self.result(self.spawner.start(str(work_tree)))

    def test_a_clean_repository_is_clean(self) -> None:
        self.assertEqual(self.check(self.repo), Dirty.CLEAN)

    def test_untracked_staged_and_unstaged_changes_are_dirty(self) -> None:
        changes: dict[str, Callable[[], object]] = {
            "untracked": lambda: (self.repo / "new").write_text("x\n"),
            "staged": lambda: ((self.repo / "new").write_text("x\n"), git(self.repo, "add", "new")),
            "unstaged": lambda: (self.repo / "tracked").write_text("b\n"),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                change()
                self.assertEqual(self.check(self.repo), Dirty.DIRTY)
                git(self.repo, "reset", "-q", "--hard")
                git(self.repo, "clean", "-q", "-f")
                self.assertEqual(self.check(self.repo), Dirty.CLEAN)

    def test_a_gitignored_file_is_clean(self) -> None:
        (self.repo / "ignored").write_text("x\n")
        self.assertEqual(self.check(self.repo), Dirty.CLEAN)

    def test_an_edit_inside_a_submodules_tree_is_clean(self) -> None:
        library = new_repo(self.scratch / "library")
        git(self.repo, "submodule", "add", "-q", str(library), "lib")
        git(self.repo, "commit", "-q", "-m", "lib")
        self.assertEqual(self.check(self.repo), Dirty.CLEAN)

        (self.repo / "lib" / "new").write_text("x\n")
        self.assertEqual(self.check(self.repo), Dirty.CLEAN)
        self.assertEqual(self.check(self.repo / "lib"), Dirty.DIRTY, "the submodule's own check sees it")

    def test_a_directory_in_no_repository_is_unknown(self) -> None:
        plain = self.scratch / "plain"
        plain.mkdir()
        self.assertEqual(self.check(plain), Dirty.UNKNOWN)

    def test_git_variables_kitty_inherited_point_the_check_nowhere_else(self) -> None:
        elsewhere = new_repo(self.scratch / "elsewhere")
        (elsewhere / "new").write_text("x\n")
        environ = {**_ENV, "GIT_DIR": str(elsewhere / ".git"), "GIT_WORK_TREE": str(elsewhere)}
        spawner = GitStatusSpawner(self.watch, self.git_path, environ)
        self.assertEqual(self.result(spawner.start(str(self.repo))), Dirty.CLEAN)

    def test_without_git_a_start_fails(self) -> None:
        with self.assertRaises(FileNotFoundError):
            GitStatusSpawner(self.watch, None, _ENV).start(str(self.repo))

    def test_a_stash_shown_as_a_header_is_no_entry(self) -> None:
        (self.repo / "tracked").write_text("b\n")
        git(self.repo, "stash", "-q")
        git(self.repo, "config", "status.showStash", "true")
        self.assertEqual(self.check(self.repo), Dirty.CLEAN, "`# stash 1` alone")
        (self.repo / "new").write_text("x\n")
        self.assertEqual(self.check(self.repo), Dirty.DIRTY, "an entry after the header")

    def test_a_header_split_across_reads_is_still_no_entry(self) -> None:
        fake_git = self.scratch / "git"
        fake_git.write_text("#!/bin/sh\nprintf '# st'\nsleep 0.1\nprintf 'ash 1\\000'\n")
        fake_git.chmod(0o755)
        spawner = GitStatusSpawner(self.watch, str(fake_git), _ENV)
        self.assertEqual(self.result(spawner.start(str(self.repo))), Dirty.CLEAN)

    def test_output_is_dirty_at_once_and_close_kills_the_running_check_leaving_no_fd(self) -> None:
        fake_git = self.scratch / "git"
        fake_git.write_text("#!/bin/sh\nprintf x\nexec sleep 600\n")
        fake_git.chmod(0o755)
        spawner = GitStatusSpawner(self.watch, str(fake_git), _ENV)
        fds = os.listdir("/proc/self/fd")
        check = spawner.start(str(self.repo))
        (pid,) = self.watch.watched

        outcome = poll(check.poll, _DEADLINE_S, 0.002)
        self.assertEqual(outcome, Dirty.DIRTY)
        self.assertIn(pid, self.watch.watched, "still running")
        check.close()
        check.close()

        self.watch.reap_all()
        status = self.watch.statuses[pid]
        self.assertTrue(os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGKILL)
        self.assertEqual(sorted(os.listdir("/proc/self/fd")), sorted(fds))


if __name__ == "__main__":
    unittest.main()

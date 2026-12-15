"""Repo locator and Repo facts reader, against real temporary repositories: where a directory's repository is, its branch, and the operation in progress."""

from __future__ import annotations

import itertools
import os
import unittest
from dataclasses import replace
from pathlib import Path

from kitty_workspaces.repo_files import OsRepoFiles, PathKind, RepoPlace, locate, read_facts
from kitty_workspaces.repo_status import Operation, RepoStatus
from repo_fixtures import conflicting_repo, git, git_stops, new_repo, short_commit, stopped_rebase, temp_dir

FILES = OsRepoFiles()
MARKERS = (
    ("rebase-merge", Operation.REBASE),
    ("rebase-apply", Operation.REBASE),
    ("MERGE_HEAD", Operation.MERGE),
    ("CHERRY_PICK_HEAD", Operation.CHERRY_PICK),
    ("REVERT_HEAD", Operation.REVERT),
    ("BISECT_LOG", Operation.BISECT),
)
"""git's marker entries in a git directory, in the order that decides which operation shows when several exist."""


class MountedAt:
    """The real filesystem with another filesystem mounted at `mount_point`: everything under it is on another device."""

    def __init__(self, mount_point: Path) -> None:
        self._mount_point = str(mount_point)

    def kind(self, path: str) -> PathKind:
        kind = FILES.kind(path)
        if path == self._mount_point or path.startswith(self._mount_point + os.sep):
            return replace(kind, device=kind.device + 1)
        return kind

    def read_bytes(self, path: str, limit: int) -> bytes:
        return FILES.read_bytes(path, limit)

    def real_path(self, path: str) -> str:
        return FILES.real_path(path)


class LocateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = temp_dir(self)
        self.repo = new_repo(self.scratch / "repo")

    def test_a_path_through_a_symlink_gives_the_same_git_directory(self) -> None:
        link = self.scratch / "link"
        link.symlink_to(self.repo)
        place = locate(str(link), FILES)
        self.assertEqual(place and place.git_dir, str(self.repo / ".git"))

    def test_a_link_into_a_repositorys_subdirectory_is_in_that_repository(self) -> None:
        (self.repo / "nvim" / "lua").mkdir(parents=True)
        config = self.scratch / "config"
        config.mkdir()
        (config / "nvim").symlink_to(self.repo / "nvim")
        expected = RepoPlace(str(self.repo / ".git"), str(self.repo))
        for directory in (config / "nvim", config / "nvim" / "lua"):
            with self.subTest(directory=str(directory)):
                self.assertEqual(locate(str(directory), FILES), expected)

    def test_a_link_out_of_a_repository_is_in_none_as_git_says(self) -> None:
        (self.scratch / "outside" / "deep").mkdir(parents=True)
        (self.repo / "vendor").symlink_to(Path("..") / "outside")
        self.assertIsNone(locate(str(self.repo / "vendor" / "deep"), FILES))

    def test_a_directory_in_no_repository_has_none(self) -> None:
        plain = self.scratch / "plain"
        plain.mkdir()
        for directory in (
            str(plain),
            str(self.scratch / "gone"),
            "",
            "relative/dir",
            str(self.repo / ".git" / "HEAD"),
            f"{plain}\0x",
        ):
            with self.subTest(directory=directory):
                self.assertIsNone(locate(directory, FILES))

    def test_the_walk_stops_at_a_mount_point(self) -> None:
        mount_point = self.repo / "mnt"
        below = mount_point / "data"
        below.mkdir(parents=True)
        files = MountedAt(mount_point)
        self.assertIsNone(locate(str(below), files))
        self.assertIsNone(locate(str(mount_point), files))
        self.assertEqual(locate(str(self.repo), files), RepoPlace(str(self.repo / ".git"), str(self.repo)))

    def test_a_git_file_that_points_nowhere_is_no_repository(self) -> None:
        broken = self.repo / "broken"
        broken.mkdir()
        cases = {
            "no gitdir line": "not a git file\n",
            "a gitdir that is gone": "gitdir: ../nowhere\n",
            "an empty gitdir": "gitdir: \n",
            "a gitdir with a NUL": "gitdir: /tmp/a\0b\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                (broken / ".git").write_text(text)
                self.assertIsNone(locate(str(broken), FILES))


class CheckoutKindTest(unittest.TestCase):
    """A main checkout, a linked worktree and a submodule: each its own git directory, only the worktree flagged."""

    def setUp(self) -> None:
        self.scratch = temp_dir(self)
        self.repo = new_repo(self.scratch / "repo")
        self.other = new_repo(self.scratch / "other", branch="trunk")
        git(self.repo, "submodule", "add", "-q", str(self.other), "lib")
        git(self.repo, "commit", "-q", "-m", "lib")
        self.worktree = self.scratch / "worktree"
        git(self.repo, "worktree", "add", "-q", "-b", "side", str(self.worktree))
        self.git_dir = self.repo / ".git"

    def assertCheckout(self, work_tree: Path, git_dir: Path, status: RepoStatus) -> None:
        nested = work_tree / "src" / "deep"
        nested.mkdir(parents=True, exist_ok=True)
        for directory in (work_tree, nested):
            with self.subTest(directory=str(directory)):
                place = locate(str(directory), FILES)
                self.assertEqual(place, RepoPlace(str(git_dir), str(work_tree)))
                self.assertEqual(read_facts(place.git_dir if place else "", FILES), status)

    def test_a_main_checkout_is_no_linked_worktree(self) -> None:
        self.assertCheckout(self.repo, self.git_dir, RepoStatus("main"))

    def test_a_linked_worktree_is_flagged(self) -> None:
        self.assertCheckout(
            self.worktree, self.git_dir / "worktrees" / "worktree", RepoStatus("side", linked_worktree=True)
        )

    def test_a_detached_linked_worktree_is_flagged_and_detached(self) -> None:
        detached = self.scratch / "detached"
        git(self.repo, "worktree", "add", "-q", "--detach", str(detached))
        commit = short_commit(detached)
        self.assertCheckout(
            detached,
            self.git_dir / "worktrees" / "detached",
            RepoStatus(commit, detached=True, linked_worktree=True),
        )

    def test_a_submodule_is_its_own_repository_never_a_worktree(self) -> None:
        self.assertCheckout(self.repo / "lib", self.git_dir / "modules" / "lib", RepoStatus("trunk"))

    def test_a_submodule_inside_a_linked_worktree_is_never_a_worktree(self) -> None:
        git(self.worktree, "submodule", "update", "--init", "-q")
        commit = short_commit(self.other)
        self.assertCheckout(
            self.worktree / "lib",
            self.git_dir / "worktrees" / "worktree" / "modules" / "lib",
            RepoStatus(commit, detached=True),
        )


class ReadFactsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = new_repo(temp_dir(self) / "repo")
        self.git_dir = str(self.repo / ".git")

    def test_a_branch_checked_out_is_its_name(self) -> None:
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("main"))
        git(self.repo, "switch", "-q", "-c", "feature/repo-status")
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("feature/repo-status"))

    def test_a_detached_head_is_its_short_commit_hash(self) -> None:
        git(self.repo, "switch", "-q", "--detach")
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus(short_commit(self.repo), detached=True))

    def test_a_head_that_makes_no_sense_or_could_draw_on_the_terminal_tells_nothing(self) -> None:
        head = Path(self.git_dir) / "HEAD"
        cases = {
            "garbage": "not a ref\n",
            "a short hash": "abc1234\n",
            "an escape sequence": "ref: refs/heads/a\x1b[2Jb\n",
            "a C1 control": "ref: refs/heads/a\u009bb\n",
            "an empty branch": "ref: refs/heads/\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                head.write_text(text)
                self.assertIsNone(read_facts(self.git_dir, FILES))

    def test_a_git_directory_without_head_tells_nothing(self) -> None:
        self.assertIsNone(read_facts(str(self.repo), FILES))


class ReadOperationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = temp_dir(self)
        self.repo = conflicting_repo(self.scratch / "repo")
        self.git_dir = str(self.repo / ".git")
        self.rebasing = stopped_rebase(self.repo)

    def test_each_operation_stopped_on_a_conflict_shows_until_it_is_aborted(self) -> None:
        cases = {  # name: (branch checked out, the command that stops, its operation's status)
            "rebase, merge backend": ("topic", ("rebase", "main"), self.rebasing),
            "rebase, apply backend": ("topic", ("rebase", "--apply", "main"), self.rebasing),
            "merge": ("main", ("merge", "topic"), RepoStatus("main", operation=Operation.MERGE)),
            "cherry-pick": ("main", ("cherry-pick", "topic"), RepoStatus("main", operation=Operation.CHERRY_PICK)),
            "revert": ("main", ("revert", "--no-edit", "topic"), RepoStatus("main", operation=Operation.REVERT)),
        }
        for name, (branch, command, status) in cases.items():
            with self.subTest(name):
                git(self.repo, "switch", "-q", branch)
                git_stops(self.repo, *command)
                self.assertEqual(read_facts(self.git_dir, FILES), status)
                git(self.repo, command[0], "--abort")
                self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus(branch))

    def test_a_bisect_shows_until_it_is_reset(self) -> None:
        git(self.repo, "bisect", "start")
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("main", operation=Operation.BISECT))
        git(self.repo, "bisect", "reset")
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("main"))

    def test_of_two_markers_the_first_in_git_s_order_shows(self) -> None:
        git_dir = Path(self.git_dir)
        for (first, operation), (second, _) in itertools.combinations(MARKERS, 2):
            with self.subTest(first=first, second=second):
                for name in (first, second):
                    make_marker(git_dir / name)
                try:
                    self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("main", operation=operation))
                finally:
                    for name in (first, second):
                        remove_marker(git_dir / name)

    def test_a_merge_stopped_during_a_bisect_shows_as_the_merge(self) -> None:
        git(self.repo, "bisect", "start")
        git_stops(self.repo, "merge", "topic")
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("main", operation=Operation.MERGE))

    def test_a_rebase_in_a_linked_worktree_shows_in_its_git_directory_only(self) -> None:
        worktree = self.scratch / "wt"
        git(self.repo, "worktree", "add", str(worktree), "topic")
        git_stops(worktree, "rebase", "main")
        place = locate(str(worktree), FILES)
        assert place is not None, "the worktree is in no repository"
        self.assertEqual(read_facts(place.git_dir, FILES), replace(self.rebasing, linked_worktree=True))
        self.assertEqual(read_facts(self.git_dir, FILES), RepoStatus("main"))


def make_marker(path: Path) -> None:
    """Create git's marker entry `path`: a directory for a rebase, an empty file otherwise."""
    if path.name.startswith("rebase-"):
        path.mkdir()
    else:
        path.touch()


def remove_marker(path: Path) -> None:
    if path.is_dir():
        path.rmdir()
    else:
        path.unlink()


if __name__ == "__main__":
    unittest.main()

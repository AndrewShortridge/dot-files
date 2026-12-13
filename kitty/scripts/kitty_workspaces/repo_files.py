"""Repo locator and Repo facts reader: a directory's git repository, and the facts its files tell, read through a small filesystem interface.

The locator walks up from a directory to the first `.git` entry, as git
does, and stops at a mount point (git's default without
GIT_DISCOVERY_ACROSS_FILESYSTEM) and at `/`. It walks the directory's
physical path, symlinks resolved, as git does from `getcwd()`: a shell
reports its logical `$PWD`, and a link into a repository's subdirectory, or
out of a repository to a directory elsewhere, would otherwise walk the
wrong parents. A `.git` directory is the git directory of a main checkout;
a `.git` file (`gitdir: <path>`, the path relative to the file's directory
or absolute) points at the git directory of a linked worktree or a
submodule. The git directory is resolved through symlinks too, so every
path into one repository gives the same Repo status store key.

The facts reader reads `HEAD` in a git directory: a symbolic ref gives the
branch name (`refs/heads/` left out), a commit id the 7-character hash and
the detached flag. HEAD is read at most HEAD_LIMIT bytes, and a label with a
control character is refused: the Sidebar writes it to its tty. A git
directory holding a `commondir` file is a linked worktree's, and its Repo
status carries the linked-worktree flag; a submodule's git directory, its
own repository, holds none, even one under a worktree's. This is git's own
rule (`get_common_dir`), so it reads the git directory alone, as the Repo
status store, keyed by git directory, needs. The operation in progress is
the first of git's marker entries present, in this order: `rebase-merge/`
or `rebase-apply/` (rebase, `git am` too), `MERGE_HEAD`,
`CHERRY_PICK_HEAD`, `REVERT_HEAD`, `BISECT_LOG`. They are read in the git
directory given, which for a linked worktree is its own
(`.git/worktrees/<name>`), so an operation there shows on its rows only.

Neither ever runs git; both run inline on kitty's main thread: the locator
a few `stat`s per directory level, the facts reader one small read, one
`stat` for `commondir` and at most six for the operation markers.
"""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from typing import Final, Protocol

from kitty_workspaces.repo_status import Operation, RepoStatus

HEAD_LIMIT: Final = 4096
"""The most of a `HEAD` or `.git` file read: either holds one line."""
_SHORT_HASH: Final = 7
_COMMIT_ID: Final = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_BRANCH_REF: Final = "refs/heads/"
_OPERATION_MARKERS: Final = (
    ("rebase-merge", Operation.REBASE),
    ("rebase-apply", Operation.REBASE),
    ("MERGE_HEAD", Operation.MERGE),
    ("CHERRY_PICK_HEAD", Operation.CHERRY_PICK),
    ("REVERT_HEAD", Operation.REVERT),
    ("BISECT_LOG", Operation.BISECT),
)
"""git's marker entries in a git directory, in the order that decides which operation shows when several exist."""


@dataclass(frozen=True, slots=True)
class PathKind:
    """What a path names, as the locator needs it."""

    device: int
    is_dir: bool
    is_file: bool


class RepoFiles(Protocol):
    """The filesystem as the locator and the facts reader read it."""

    def kind(self, path: str) -> PathKind:
        """What `path` names, symlinks followed; OSError when it names nothing."""
        ...

    def read_bytes(self, path: str, limit: int) -> bytes:
        """At most `limit` bytes from the start of the file `path`; OSError when it cannot be read."""
        ...

    def real_path(self, path: str) -> str:
        """`path` with every symlink resolved."""
        ...


class OsRepoFiles:
    """The real filesystem."""

    def kind(self, path: str) -> PathKind:
        mode = os.stat(path)
        return PathKind(mode.st_dev, stat.S_ISDIR(mode.st_mode), stat.S_ISREG(mode.st_mode))

    def read_bytes(self, path: str, limit: int) -> bytes:
        with open(path, "rb") as file:
            return file.read(limit)

    def real_path(self, path: str) -> str:
        return os.path.realpath(path)


@dataclass(frozen=True, slots=True)
class RepoPlace:
    """Where a directory's repository is."""

    git_dir: str
    """Its git directory, symlinks resolved: the Repo status store's key."""
    work_tree: str
    """The working tree the directory is in: the directory holding `.git`, by its physical path (symlinks resolved)."""


class _NotARepository(Exception):
    """A `.git` entry git itself would refuse: the walk stops there with no repository."""


def names_a_directory(directory: str) -> bool:
    """Whether `directory` can name a directory to the Repo locator: an absolute path holding no NUL byte.

    A path holding a NUL byte names no directory, as for the system, which
    rejects it (`os.path.realpath` raises on it).
    """
    return os.path.isabs(directory) and "\0" not in directory


def locate(directory: str, files: RepoFiles) -> RepoPlace | None:
    """The repository `directory` is in; None outside any, or when `directory` is not an absolute, existing directory."""
    if not names_a_directory(directory):
        return None
    current = files.real_path(directory)
    try:
        here = files.kind(current)
        if not here.is_dir:
            return None
        while True:
            place = _dot_git(current, files)
            if place is not None:
                return place
            parent = os.path.dirname(current)
            if parent == current:
                return None
            above = files.kind(parent)
            if above.device != here.device:
                return None
            current, here = parent, above
    except (OSError, _NotARepository):
        return None


def _dot_git(directory: str, files: RepoFiles) -> RepoPlace | None:
    """The repository whose `.git` entry is in `directory`; None when it has none."""
    dot_git = os.path.join(directory, ".git")
    try:
        kind = files.kind(dot_git)
    except OSError:
        return None
    if kind.is_dir:
        return RepoPlace(files.real_path(dot_git), directory)
    if not kind.is_file:
        raise _NotARepository(dot_git)
    first_line = files.read_bytes(dot_git, HEAD_LIMIT).split(b"\n", 1)[0].rstrip(b"\r")
    if not first_line.startswith(b"gitdir:"):
        raise _NotARepository(dot_git)
    target = first_line.removeprefix(b"gitdir:").strip()
    if not target or b"\0" in target:
        raise _NotARepository(dot_git)
    git_dir = os.path.join(directory, os.fsdecode(target))
    if not files.kind(git_dir).is_dir:
        raise _NotARepository(git_dir)
    return RepoPlace(files.real_path(git_dir), directory)


def read_facts(git_dir: str, files: RepoFiles) -> RepoStatus | None:
    """The Repo status the files of `git_dir` tell; None when its `HEAD` cannot be read or makes no sense."""
    try:
        raw = files.read_bytes(os.path.join(git_dir, "HEAD"), HEAD_LIMIT)
        head = raw.split(b"\n", 1)[0].decode().strip()
    except (OSError, UnicodeDecodeError):
        return None
    if head.startswith("ref:"):
        ref = head.removeprefix("ref:").strip()
        label = ref.removeprefix(_BRANCH_REF) if ref.startswith(_BRANCH_REF) else ref.removeprefix("refs/")
        detached = False
    elif _COMMIT_ID.fullmatch(head):
        label = head[:_SHORT_HASH]
        detached = True
    else:
        return None
    if not label or any(unicodedata.category(char) == "Cc" for char in label):
        return None
    return RepoStatus(
        label,
        detached=detached,
        linked_worktree=_holds_commondir(git_dir, files),
        operation=_operation(git_dir, files),
    )


def _holds_commondir(git_dir: str, files: RepoFiles) -> bool:
    """Whether `git_dir` is a linked worktree's: it holds a `commondir` file, which a submodule's does not."""
    try:
        return files.kind(os.path.join(git_dir, "commondir")).is_file
    except OSError:
        return False


def _operation(git_dir: str, files: RepoFiles) -> Operation:
    """The operation in progress in `git_dir`: the first marker entry present; NONE when there is none."""
    for name, operation in _OPERATION_MARKERS:
        try:
            files.kind(os.path.join(git_dir, name))
        except OSError:
            continue
        return operation
    return Operation.NONE

"""Repo status: what the Sidebar shows of a Workspace repo, one frozen value per git directory. Pure, no I/O.

The Repo status store (repo_status_store) owns these values; the row step
puts each Workspace's on its row (domain.WorkspaceRow.repo), the row codec
carries it to the Sidebar, and the Sidebar view draws it on the row's
second line. The tab bar and the Workspace picker are meant to read the same
value later.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass


class Operation(enum.IntEnum):
    """The git operation in progress in a repository; the values are the row codec's."""

    NONE = 0
    REBASE = 1
    MERGE = 2
    CHERRY_PICK = 3
    REVERT = 4
    BISECT = 5


class Dirty(enum.IntEnum):
    """Whether a repository has uncommitted changes; the values are the row codec's."""

    NOT_YET_CHECKED = 0
    CLEAN = 1
    DIRTY = 2
    UNKNOWN = 3
    """git was asked and could not tell (too slow, an error, git missing)."""


@dataclass(frozen=True, slots=True)
class RepoStatus:
    branch_label: str
    """The branch checked out, or the 7-character commit hash when `detached`."""
    detached: bool = False
    """No branch is checked out: HEAD names a commit."""
    linked_worktree: bool = False
    """The git directory is a linked worktree's (it holds `commondir`), never a submodule's."""
    operation: Operation = Operation.NONE
    dirty: Dirty = Dirty.NOT_YET_CHECKED

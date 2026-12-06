"""Workspace order: the next, previous or Nth Workspace. Pure, no I/O.

"Previous" is one step back in Workspace order, not the previously active
Workspace (that is kitty's native `goto_session -1`).
"""

from __future__ import annotations

import enum
from collections.abc import Sequence

from kitty_workspaces.domain import WorkspaceRow, active_row


class Direction(enum.Enum):
    NEXT = 1
    PREVIOUS = -1


def neighbour(rows: Sequence[WorkspaceRow], direction: Direction) -> WorkspaceRow | None:
    """The Workspace one step along Workspace order, wrapping at both ends.

    With no active Workspace, NEXT goes to the first and PREVIOUS to the last.
    """
    if not rows:
        return None
    active = active_row(rows)
    if active is None:
        return rows[0] if direction is Direction.NEXT else rows[-1]
    return rows[(rows.index(active) + direction.value) % len(rows)]


def numbered(rows: Sequence[WorkspaceRow], number: int) -> WorkspaceRow | None:
    """The Workspace numbered `number` (its 1-based index); None when no Workspace has it."""
    return next((row for row in rows if row.index == number), None)

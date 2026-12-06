"""Navigation use case: move the OS window kitty acts on to another Workspace along Workspace order."""

from __future__ import annotations

from kitty_workspaces import workspace_order
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.ports import Workspaces, rows_in
from kitty_workspaces.workspace_order import Direction


def step(workspaces: Workspaces, direction: Direction) -> None:
    """Switch to the next or previous Workspace, wrapping around."""
    _go(workspaces, workspace_order.neighbour(rows_in(workspaces, None), direction))


def select(workspaces: Workspaces, number: int) -> None:
    """Switch to Workspace number `number`; nothing happens when there is none."""
    _go(workspaces, workspace_order.numbered(rows_in(workspaces, None), number))


def _go(workspaces: Workspaces, row: WorkspaceRow | None) -> None:
    if row is not None and not row.is_active:
        workspaces.switch_to(row.name)

"""The Workspaces port: what the use cases ask of kitty, in Workspace terms. Adapter: adapter.KittyWorkspaces."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from kitty_workspaces.domain import OSWindowSnapshot, WorkspaceRow, workspace_rows


class Workspaces(Protocol):
    """The Workspaces and the Sidebar of one kitty process."""

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        """The OS window holding window `window_id`, else (None) the one kitty acts on; None when there is none."""
        ...

    def switch_to(self, name: str) -> None:
        """Make the Workspace `name` the active one, focusing its most recently focused window.

        A Workspace that is not open is opened from its Workspace recipe.
        """
        ...

    def create(self, name: str, cwd: str) -> None:
        """Open a tab in directory `cwd` as the first tab of the new Workspace `name`, and make that Workspace active.

        The Workspace has no recipe until one is saved (save_recipe).
        """
        ...

    def save_recipe(self, name: str, recipes_dir: Path) -> None:
        """Save the open Workspace `name` as its Workspace recipe in `recipes_dir`, replacing an older one."""
        ...

    def sidebar_window_ids(self) -> tuple[int, ...]:
        """The windows of every Sidebar of this kitty; normally at most one."""
        ...

    def dock_sidebar(self) -> None:
        """Dock a Sidebar to the left of the OS window kitty acts on, without taking focus."""
        ...

    def close_window(self, window_id: int) -> None:
        """Close the window, without confirmation."""
        ...

    def release_sidebar_focus(self) -> None:
        """Hand keyboard focus back from the Sidebar to the window that had it before."""
        ...


def rows_in(workspaces: Workspaces, window_id: int | None) -> tuple[WorkspaceRow, ...]:
    """The Workspace rows of the OS window `workspaces.os_window(window_id)`; none when there is no such OS window."""
    snapshot = workspaces.os_window(window_id)
    return () if snapshot is None else workspace_rows(snapshot)

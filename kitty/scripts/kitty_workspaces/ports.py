"""The Workspaces port: what the use cases ask of kitty, in Workspace terms. Adapter: adapter.KittyWorkspaces."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from kitty_workspaces_recency import RecencyEntry

from kitty_workspaces.domain import OpenWorkspaces, OSWindowSnapshot, WorkspaceRow, workspace_rows


class Workspaces(Protocol):
    """The Workspaces and the Sidebar of one kitty process."""

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        """The OS window holding window `window_id`, else (None) the one kitty acts on; None when there is none."""
        ...

    def open_workspaces(self) -> OpenWorkspaces:
        """The Workspaces open in any OS window of this kitty, and the active one of the OS window kitty acts on."""
        ...

    def recency(self) -> Mapping[str, RecencyEntry]:
        """Workspace recency of this kitty, read-only: when each Workspace was last active and how often.

        It holds every Workspace switched to since kitty started (and, in the
        Main kitty, before its restart), closed ones included.
        """
        ...

    def lasting_tab_ids_to_keep(self, snapshots_dir: Path) -> frozenset[str]:
        """The Lasting tab ids a Tab drawer's orphan cleanup keeps: those open tabs carry and those of the snapshot index.

        The index is the one in `snapshots_dir` (snapshot_files.snapshots_dir), whose tabs a restart of the
        Main kitty brings back. Raises snapshot_index.SnapshotIndexError when that index cannot be read: then
        no one can tell which ids a restart brings back.
        """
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
        """Save the open Workspace `name` as its Workspace recipe in `recipes_dir`, replacing an older one.

        The save runs inside kitty's process (the Workspace kitten's `save-recipe NAME DIR`, save.save_open) and
        tells the Sidebar; a failure, such as `name` not being open, raises here.
        """
        ...

    def has_recipe(self, name: str, recipes_dir: Path) -> bool:
        """Whether the Workspace `name` has a Workspace recipe in `recipes_dir`; without one it is Ad-hoc."""
        ...

    def close(self, name: str | None) -> None:
        """Close the open Workspace `name` and all of its tabs, as kitty's `close_session` does.

        kitty asks first when one of its windows is busy. None closes the
        session of kitty's active window, which on a tab of no Workspace only
        rings the bell (`close_session .`).
        """
        ...

    def ask_to_close(self, name: str, recipes_dir: Path) -> None:
        """Open the close prompt over kitty's active window, offering to save `name`'s recipe in `recipes_dir` first."""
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

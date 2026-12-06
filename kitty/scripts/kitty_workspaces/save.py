"""Save use case: keep the active Workspace as a Workspace recipe, so it can be reopened after it is closed."""

from __future__ import annotations

from pathlib import Path

from kitty_workspaces.ports import Workspaces


class NoActiveWorkspace(Exception):
    """The active tab belongs to no Workspace, so there is nothing to save."""


def save_active(workspaces: Workspaces, recipes_dir: Path) -> None:
    """Save the active Workspace of the OS window kitty acts on as its recipe in `recipes_dir`, replacing an older one."""
    here = workspaces.os_window(None)
    name = None if here is None else here.active_workspace
    if name is None:
        raise NoActiveWorkspace("No active Workspace to save: this tab belongs to no Workspace")
    workspaces.save_recipe(name, recipes_dir)

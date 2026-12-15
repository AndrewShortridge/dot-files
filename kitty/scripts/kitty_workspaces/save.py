"""Save use case: keep an open Workspace as its Workspace recipe, so it can be reopened after it is closed.

`g s` saves the active Workspace; `g x` answered "y" saves the Ad-hoc
Workspace it is about to close, by name. Both run in kitty's process (the
Workspace kitten) and capture the Workspace as a snapshot pass does: each tab
with its layout, split sizes and user-set title, and each window in its
directory, running its Resumable program again (`nvim` on the same files, a
coding agent resuming its conversation) or else a shell. The snapshot writer
writes that in recipe mode, with no Lasting tab id, into the Workspace recipes
directory, replacing an older recipe at once (a crash never leaves half a
recipe). Then the Sidebar is told, so the Workspace's `+` goes. Saving never
touches a Workspace snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from kitty_workspaces.resumable_programs import ResumableRules
from kitty_workspaces.snapshot_writer import TabCapture, recipe_text


class NoActiveWorkspace(Exception):
    """The active tab belongs to no Workspace, so there is nothing to save."""


class WorkspaceNotOpen(Exception):
    """The Workspace asked for is not open in this kitty, so there is nothing to save."""


@dataclass(frozen=True, slots=True)
class CapturedWorkspace:
    """An open Workspace as a snapshot pass captures it."""

    name: str
    tabs: tuple[TabCapture, ...]
    """Its tabs in tab-bar order, OS window by OS window."""


class Recipes(Protocol):
    """The Workspace recipes of the kitty the Workspace kitten runs in, and what saving one reads of that kitty."""

    def directory(self) -> Path:
        """kitty's Workspace recipes directory."""
        ...

    def capture(self, name: str | None) -> CapturedWorkspace | None:
        """The open Workspace `name` (None: the active Workspace of the OS window kitty acts on), captured as a
        snapshot pass does; None when it is not open, or the active tab belongs to no Workspace."""
        ...

    def rules(self) -> ResumableRules:
        """Which programs a recipe starts again (resumable_programs)."""
        ...

    def write(self, directory: Path, name: str, text: str) -> None:
        """Make `text` the Workspace recipe of `name` in `directory` at once, replacing an older one."""
        ...

    def changed(self) -> None:
        """A recipe was saved: the Sidebar marks the Workspaces that have none again."""
        ...


def save_active(recipes: Recipes, directory: Path) -> None:
    """Save the active Workspace of the OS window kitty acts on as its recipe in `directory`."""
    captured = recipes.capture(None)
    if captured is None:
        raise NoActiveWorkspace("No active Workspace to save: this tab belongs to no Workspace")
    _write(recipes, directory, captured)


def save_open(recipes: Recipes, name: str, directory: Path) -> None:
    """Save the open Workspace `name` as its recipe in `directory`."""
    captured = recipes.capture(name)
    if captured is None:
        raise WorkspaceNotOpen(f"No Workspace {name} is open to save")
    _write(recipes, directory, captured)


def _write(recipes: Recipes, directory: Path, captured: CapturedWorkspace) -> None:
    recipes.write(directory, captured.name, recipe_text(captured.tabs, recipes.rules()))
    recipes.changed()

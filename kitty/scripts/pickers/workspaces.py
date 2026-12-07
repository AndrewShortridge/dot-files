"""The Workspace picker's Picker source: the open Workspaces, then the Workspace recipes that are not open.

It reuses the Workspaces port (kitty_workspaces.ports), its in-process
transport, the Workspace model and Workspace order as they are, and lists the
Workspace recipes from the recipes directory. Running a row is the port's one
switch: an open Workspace is switched to, a recipe is opened as its Workspace.
The Sidebar sees the switch through its own live refresh.

With an empty query the Workspaces run before come first, most frecent first
(keyed by Workspace name); the rest keep their order.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol, runtime_checkable

from kitty_float.host import KittyInternalsMissing, KittyWindow
from kitty_workspaces.adapter import RECIPE_SUFFIX, RECIPES_DIR, KittyWorkspaces
from kitty_workspaces.ports import Workspaces, rows_in
from kitty_workspaces.transports import BossTransport, RemoteControlBoss

from pickers.frecency import frecent_first
from pickers.protocol import Field, Row
from pickers.source import RELIED_ON_BY, Opening, PickerBoss, kitty_config_dir

TITLE: Final = "Workspace picker"
PLACEHOLDER: Final = "Go to a Workspace…"
RECIPE: Final = "recipe"
"""The muted cell on a Workspace recipe's row."""


@dataclass(frozen=True, slots=True)
class Entry:
    """One row's Workspace: an open one, or a Workspace recipe that is not open."""

    name: str
    footer: str
    """What the row's footer says about it."""
    is_recipe: bool = False


def recipe_names(recipes_dir: Path) -> list[str]:
    """The names of the Workspace recipes in `recipes_dir`, sorted: the stems of its RECIPE_SUFFIX files, hidden ones
    left out; none when the directory is missing. Raises OSError when it cannot be read otherwise."""
    try:
        entries = list(os.scandir(recipes_dir))
    except FileNotFoundError:
        return []
    return sorted(
        entry.name.removesuffix(RECIPE_SUFFIX)
        for entry in entries
        if entry.name.endswith(RECIPE_SUFFIX) and not entry.name.startswith(".") and entry.is_file()
    )


class WorkspacePicker:
    """The Workspace picker's rows and how they run: the open Workspaces of the Target window's OS window in Workspace
    order, then the Workspace recipes not open, those of rank above 0 in `ranks` (by Workspace name) moved to the
    front, highest first."""

    def __init__(
        self, workspaces: Workspaces, target_window_id: int, recipes: Sequence[str], ranks: Mapping[str, int]
    ) -> None:
        self._workspaces = workspaces
        self._ranks = ranks
        open_entries = [
            Entry(row.name, _open_footer(row.tab_count, row.is_active)) for row in rows_in(workspaces, target_window_id)
        ]
        open_names = {entry.name for entry in open_entries}
        recipe_entries = [
            Entry(name, f"opens {RECIPES_DIR}/{name}{RECIPE_SUFFIX}", is_recipe=True)
            for name in recipes
            if name not in open_names
        ]
        entries = open_entries + recipe_entries
        self._entries = tuple(frecent_first(entries, self._rank, len(entries)))

    def rows(self) -> tuple[Row, ...]:
        return tuple(
            Row(
                entry.name,
                cells=(Field(RECIPE, search=True),) if entry.is_recipe else (),
                footer=(Field(entry.footer),),
                frecency=self._rank(entry),
            )
            for entry in self._entries
        )

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        """Switch to the row's Workspace, opening it from its recipe when it is not open."""
        self._workspaces.switch_to(self._entries[row].name)

    def usage_key(self, row: int) -> str:
        """A run is recorded under the Workspace's name."""
        return self._entries[row].name

    def _rank(self, entry: Entry) -> int:
        return self._ranks.get(entry.name, 0)


@runtime_checkable
class _RemoteControlled(RemoteControlBoss, Protocol):
    """kitty's Boss runs remote-control commands in its process, which the Workspaces transport needs."""


def workspaces_port(boss: PickerBoss) -> Workspaces:
    """The Workspaces port over kitty's Boss `boss`, in its process; raises KittyInternalsMissing when the Boss
    cannot run remote-control commands."""
    if not isinstance(boss, _RemoteControlled):
        raise KittyInternalsMissing("Boss.call_remote_control", RELIED_ON_BY)
    return KittyWorkspaces(BossTransport(boss))


def source(opening: Opening) -> WorkspacePicker:
    """The Workspace picker over the running kitty's Workspaces and Workspace recipes, ranked by the opening's ranks.

    Raises KittyInternalsMissing when kitty's Boss cannot run remote-control commands, or kitty has no config dir.
    """
    workspaces = workspaces_port(opening.boss)
    recipes = recipe_names(kitty_config_dir() / RECIPES_DIR)
    return WorkspacePicker(workspaces, opening.target_window_id, recipes, opening.ranks)


def _open_footer(tab_count: int, is_active: bool) -> str:
    tabs = f"{tab_count} tab" if tab_count == 1 else f"{tab_count} tabs"
    return f"active · {tabs}" if is_active else f"open · {tabs}"

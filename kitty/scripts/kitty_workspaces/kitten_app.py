"""Workspace kitten: the composition root of workspace_kitten.py, running one subcommand inside kitty's process.

Subcommands (kitten_command): next, previous, select N, last, save-recipe,
save-recipe NAME DIR, close, move-tab-forward, move-tab-backward,
sidebar-toggle, sidebar-focus, sidebar-release. Failures show in kitty's
error window, since the which-key path discards the kitten's output; the two
other programs send (`sidebar-release` from the Sidebar, `save-recipe NAME
DIR` from the close prompt) raise instead, back to the program that asked.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final, Protocol

from kitty_workspaces import close, dock_focus, kitten_command, navigate, save, sidebar_dock, tab_moves
from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.dock_focus import DockBoss
from kitty_workspaces.kitty_recipes import KittyRecipes
from kitty_workspaces.ports import Workspaces
from kitty_workspaces.save import Recipes
from kitty_workspaces.tab_bar_adapter import KittyTabBar
from kitty_workspaces.tab_moves import TabBar
from kitty_workspaces.transports import BossTransport, RemoteControlBoss
from kitty_workspaces.workspace_order import Direction

_ERROR_TITLE: Final = "Workspace kitten"


class KittenBoss(RemoteControlBoss, DockBoss, Protocol):
    """The part of kitty's Boss the kitten uses."""

    def show_error(self, title: str, msg: str) -> None: ...


def main(subcommand: Sequence[str], boss: KittenBoss) -> None:
    """Run `subcommand` on the kitty `boss` belongs to, reporting failures as the module docstring says."""
    try:
        run(subcommand, KittyWorkspaces(BossTransport(boss)), boss, KittyRecipes(boss), KittyTabBar(boss))
    except Exception as error:  # the kitten's report boundary: kitty's Boss raises bare Exceptions
        if _sent_by_a_program(subcommand):
            raise
        boss.show_error(_ERROR_TITLE, str(error))


def _sent_by_a_program(subcommand: Sequence[str]) -> bool:
    """Whether another program sends `subcommand` and waits for its outcome, rather than a key running it."""
    match subcommand:
        case [kitten_command.SIDEBAR_RELEASE] | [kitten_command.SAVE_RECIPE, _, _]:
            return True
        case _:
            return False


def run(
    subcommand: Sequence[str],
    workspaces: Workspaces,
    boss: DockBoss,
    recipes: Recipes,
    tab_bar: TabBar,
) -> None:
    """Run `subcommand`; `recipes` are kitty's Workspace recipes, to save one or to close a Workspace."""
    match subcommand:
        case [kitten_command.NEXT]:
            navigate.step(workspaces, Direction.NEXT)
        case [kitten_command.PREVIOUS]:
            navigate.step(workspaces, Direction.PREVIOUS)
        case [kitten_command.SELECT, number] if number.isdecimal():
            navigate.select(workspaces, int(number))
        case [kitten_command.LAST]:
            navigate.last(workspaces)
        case [kitten_command.SIDEBAR_TOGGLE]:
            sidebar_dock.toggle(workspaces)
        case [kitten_command.SIDEBAR_FOCUS]:
            dock_focus.focus(boss, sidebar_dock.move_here(workspaces))
        case [kitten_command.SIDEBAR_RELEASE]:
            for window_id in workspaces.sidebar_window_ids():
                dock_focus.release(boss, window_id)
        case [kitten_command.SAVE_RECIPE]:
            save.save_active(recipes, recipes.directory())
        case [kitten_command.SAVE_RECIPE, name, directory]:
            save.save_open(recipes, name, Path(directory))
        case [kitten_command.CLOSE]:
            close.close_active(workspaces, recipes.directory())
        case [kitten_command.MOVE_TAB_FORWARD]:
            tab_moves.move_active_tab(tab_bar, Direction.NEXT)
        case [kitten_command.MOVE_TAB_BACKWARD]:
            tab_moves.move_active_tab(tab_bar, Direction.PREVIOUS)
        case _:
            raise ValueError(f"{_usage()}; got {' '.join(subcommand)!r}")


def _usage() -> str:
    subcommands = (
        kitten_command.NEXT,
        kitten_command.PREVIOUS,
        f"{kitten_command.SELECT} N",
        kitten_command.LAST,
        kitten_command.SIDEBAR_TOGGLE,
        kitten_command.SIDEBAR_FOCUS,
        kitten_command.SIDEBAR_RELEASE,
        kitten_command.SAVE_RECIPE,
        f"{kitten_command.SAVE_RECIPE} NAME DIR",
        kitten_command.CLOSE,
        kitten_command.MOVE_TAB_FORWARD,
        kitten_command.MOVE_TAB_BACKWARD,
    )
    return "usage: workspace_kitten.py " + " | ".join(subcommands)

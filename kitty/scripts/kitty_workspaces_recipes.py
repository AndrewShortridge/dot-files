"""Which Workspaces of one kitty process have a Workspace recipe, for the Sidebar's `+` on an Ad-hoc Workspace.

Listing the directory and pushing rows are given to it; its only I/O is
printing a failed listing on kitty's stderr.

The refresh watcher (kitty_workspaces_watcher) starts PROCESS_RECIPES at load
with a way to list the Workspace recipes directory and a way to push the
Sidebar its rows (kitty_workspaces.sidebar_push). The directory is listed
then, and again only when:

- a recipe changed: saving one (`g s`, or `g x` answered "y") calls
  `recipes_changed()` once the recipe is in place, which re-lists and pushes
  the rows at once, so the `+` goes without waiting for a tab-bar change;
- a row step meets a Workspace name that was not among the names of the row
  step before, so a Workspace opened from a recipe, or closed and opened
  again, never keeps a `+` from an older listing.

There is no file watcher: a recipe added or removed behind kitty's back shows
once one of those happens. A directory that cannot be listed leaves every row
unmarked (no `+` rather than a wrong one) until a later listing works.

Why this module sits beside the watcher and not in the kitty_workspaces
package: see kitty_workspaces_recency. The Workspace kitten, which saves
recipes in kitty's process, imports kitty_workspaces afresh, but this module
only once, with the watcher, so the kitten's `recipes_changed()` reaches the
one store the watcher started. Like the watcher, a change to this file takes
effect after a kitty restart.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable
from typing import Final

ListRecipes = Callable[[], frozenset[str]]
"""The names (file stems) of the Workspace recipes; OSError when the directory cannot be listed."""


class RecipeNames:
    """The Workspace names with a recipe, as this kitty process last listed them."""

    def __init__(self) -> None:
        self._list: ListRecipes | None = None
        self._push: Callable[[], None] | None = None
        self._names: frozenset[str] | None = None
        """The listed names; None when never listed or the listing failed."""
        self._open: frozenset[str] = frozenset()
        """The Workspace names of the row step before."""
        self._stale = False

    def start(self, list_recipes: ListRecipes, push: Callable[[], None]) -> None:
        """List the recipes with `list_recipes`, now and when needed; `push` runs a row step."""
        self._list = list_recipes
        self._push = push
        self._relist()

    def recipe_names(self, open_names: frozenset[str]) -> frozenset[str] | None:
        """The names with a recipe, re-listed first when a recipe changed or `open_names` holds a name new since the
        row step before; None when unknown (not started, or the directory could not be listed)."""
        if self._stale or not open_names <= self._open:
            self._relist()
        self._open = open_names
        return self._names

    def recipes_changed(self) -> None:
        """A recipe was saved: re-list and push the rows now. Does nothing before `start` (outside kitty, in tests)."""
        if self._push is None:
            return
        self._stale = True
        self._push()

    def _relist(self) -> None:
        if self._list is None:
            return
        self._stale = False
        try:
            self._names = self._list()
        except OSError:
            traceback.print_exc()
            self._names = None


PROCESS_RECIPES: Final = RecipeNames()
"""This kitty's recipe names: the watcher starts it, its row step reads it, saving a recipe tells it."""


def recipes_changed() -> None:
    """A Workspace recipe was saved in kitty's process: re-list the recipes and push the Sidebar its rows."""
    PROCESS_RECIPES.recipes_changed()

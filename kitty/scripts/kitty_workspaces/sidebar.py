"""Sidebar use case: the open Workspaces of the Sidebar's OS window, switched on click or key.

The Sidebar reads the Workspaces from kitty at start and after kitty could
not be asked; in between, kitty pushes it the rows after each burst of
changes (sidebar_push), switches made from the Sidebar included. It also
reads them when a push carries no rows it can show: rows that did not fit
in a row message, or a message of another version. A row carries its agent
mark whichever way it came: kitty's `ls` lists each window's program status
records, which the read folds as the row step folds the Agent table's
(kitty_snapshot), its count capped as a row message caps it
(`row_codec.carried`). Only pushed rows carry a Repo status (a second line,
sidebar_view): a row the Sidebar read itself has none, so it is one line
until the next push. Clicks map
through the lines on screen, so either line of a row selects it; keys move
by Workspace.

A click on a row switches to that Workspace and leaves keyboard focus where it
was (the dock is skip-focus). Keys only arrive while the dock has focus, given
by the Workspace kitten's `sidebar-focus` (`g f`): j/k or the arrows move the
selection, Enter, 1-9 or a click switch and hand focus back, q or Esc only
hand it back. Focus leaving the Sidebar any other way (a click elsewhere, a
window or tab switch, another OS window) hands it back too, so the dock never
stays focusable.

When kitty cannot be asked (`transient_errors` of the Workspaces port), the
Sidebar keeps the rows it has and shows the error until a read or a push succeeds.

A read marks each Ad-hoc Workspace as kitty's pushes do, from the recipes
directory the Sidebar lists itself on each read (`recipe_names`); when that
cannot be listed, no row is marked.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Final

from kitty_workspaces import terminal_input
from kitty_workspaces.domain import OSWindowSnapshot, WorkspaceRow, active_row, ad_hoc_marked, workspace_rows
from kitty_workspaces.ports import Workspaces
from kitty_workspaces.row_codec import carried
from kitty_workspaces.sidebar_view import SidebarView, render
from kitty_workspaces.terminal_input import Focus, InputEvent, Key, Mouse
from kitty_workspaces.workspace_order import numbered

_SELECTION_STEPS: Final = {
    "j": 1,
    terminal_input.DOWN: 1,
    "k": -1,
    terminal_input.UP: -1,
}
_NUMBER_KEYS: Final = frozenset("123456789")
_RELEASE_KEYS: Final = frozenset({"q", terminal_input.ESCAPE})


@dataclass
class Sidebar:
    """What the Sidebar shows, and what its input does to it and to kitty."""

    workspaces: Workspaces
    window_id: int
    """The Sidebar dock's own window: its OS window's Workspaces are the ones shown."""
    transient_errors: tuple[type[Exception], ...]
    """What the Workspaces port raises when kitty cannot be asked right now."""
    recipe_names: Callable[[], frozenset[str]]
    """The Workspace names with a recipe; OSError when they cannot be listed."""
    _rows: tuple[WorkspaceRow, ...] = field(default=(), init=False)
    _focused: bool = field(default=False, init=False)
    _selection: int | None = field(default=None, init=False)
    """Index of the Workspace under the keyboard selection; shown only while focused."""
    _error: str | None = field(default=None, init=False)
    _view: SidebarView = field(default_factory=lambda: render((), 0, 0, None), init=False)

    def start(self) -> None:
        """Read the Workspaces, and whether the dock already has focus.

        `g f` docks and focuses the Sidebar before it runs, so it never hears
        that focus arrived.
        """
        snapshot = self._read()
        if snapshot is not None and snapshot.sidebar_focused:
            self._focus(True)

    def refresh(self) -> None:
        """Re-read the Workspaces from kitty."""
        self._read()

    def pushed(self, rows: tuple[WorkspaceRow, ...]) -> None:
        """Take over the rows kitty pushed: kitty is reachable, so any error shown is over."""
        self._error = None
        self._take(rows)

    @property
    def failed(self) -> bool:
        """Kitty could not be asked last time: the error shows until the Workspaces are read or pushed again."""
        return self._error is not None

    def view(self, width: int, height: int) -> SidebarView:
        """Lay out the Sidebar; clicks map to rows of the view laid out last, the one on screen."""
        selected = self._selection if self._focused else None
        self._view = render(self._rows, width, height, selected, self._error)
        return self._view

    def handle(self, event: InputEvent) -> None:
        match event:
            case Focus(focused=focused):
                self._focus(focused)
            case Mouse(button=terminal_input.LEFT_BUTTON, pressed=True, y=y):
                self._switch(self._view.row_at(y))
            case Mouse():
                pass
            case Key(name=name):
                self._key(name)

    def _read(self) -> OSWindowSnapshot | None:
        """The Sidebar's OS window, its rows taken over; None when it cannot be read and the old rows stay."""
        try:
            snapshot = self.workspaces.os_window(self.window_id)
        except self.transient_errors as error:
            self._show(error)
            return None
        self._error = None
        if snapshot is None:
            self._take(())
            return None
        rows = tuple(_carried(row) for row in workspace_rows(snapshot))
        self._take(ad_hoc_marked(rows, self._recipe_names()))
        return snapshot

    def _recipe_names(self) -> frozenset[str] | None:
        try:
            return self.recipe_names()
        except OSError:
            return None

    def _take(self, rows: tuple[WorkspaceRow, ...]) -> None:
        self._rows = rows
        if self._selection is not None:
            self._selection = min(self._selection, len(self._rows)) or None

    def _focus(self, focused: bool) -> None:
        """Gaining focus starts the selection on the active Workspace; losing it hands focus back for good."""
        if focused:
            self._focused = True
            active = active_row(self._rows)
            self._selection = active.index if active is not None else 1 if self._rows else None
        elif self._focused:
            self._release()

    def _key(self, name: str) -> None:
        if name in _SELECTION_STEPS:
            self._selection = _stepped(self._selection, _SELECTION_STEPS[name], len(self._rows))
        elif name == terminal_input.ENTER and self._selection is not None:
            self._switch(numbered(self._rows, self._selection))
        elif name in _NUMBER_KEYS:
            self._switch(numbered(self._rows, int(name)))
        elif name in _RELEASE_KEYS:
            self._release()

    def _switch(self, row: WorkspaceRow | None) -> None:
        """Switch to `row`'s Workspace, handing focus back first so the switch moves it from the window before."""
        if row is None:
            return
        if self._focused:
            self._release()
        active = active_row(self._rows)
        if active is None or active.name != row.name:  # current rows: a clicked row may show an older state
            self._tell(lambda: self.workspaces.switch_to(row.name))

    def _release(self) -> None:
        """Hand focus back once: unfocused first, so the focus-out report this causes changes nothing."""
        self._focused = False
        self._tell(self.workspaces.release_sidebar_focus)

    def _tell(self, request: Callable[[], None]) -> None:
        try:
            request()
        except self.transient_errors as error:
            self._show(error)

    def _show(self, error: Exception) -> None:
        """Show `error` until the Workspaces are read again."""
        self._error = str(error) or type(error).__name__


def _carried(row: WorkspaceRow) -> WorkspaceRow:
    """`row` as a row message carries it (`row_codec.carried`); copied only when its agent count is over the cap."""
    mark = carried(row.agent)
    return row if mark is row.agent else replace(row, agent=mark)


def _stepped(selection: int | None, step: int, count: int) -> int | None:
    """The selection `step` rows on, stopping at the first and last rows."""
    if count == 0:
        return None
    if selection is None:
        return 1 if step > 0 else count
    return min(max(selection + step, 1), count)

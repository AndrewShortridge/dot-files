"""Tab-move use case: move the active tab one step along the tab bar without changing Workspace order.

The Workspace kitten's `move-tab-forward`/`move-tab-backward` run it. It makes
the moves the move planner (tab_move_planner) plans with kitty's own tab-move
actions, focusing each tab it moves first, and gives focus back to the tab
that was active.

A tab of no Workspace sees the same tab bar as the active Workspace's tabs
only when that Workspace is also the one kitty switched to last (the tab bar
filter's `session:~`): reaching a Workspace's tab without switching to the
Workspace (focusing it from a picker) leaves another one there. Before each
move of a tab other than the active one, the use case checks that the tab
bar it sees is the one planned; when it is not, the active tab makes that
trade itself, as kitty's own move would.
"""

from __future__ import annotations

from typing import Protocol

from kitty_workspaces.tab_move_planner import TabBarState, TabMove, plan_move
from kitty_workspaces.workspace_order import Direction


class TabBar(Protocol):
    """The tab bar of the OS window kitty acts on. Adapter: tab_bar_adapter.KittyTabBar."""

    def state(self) -> TabBarState | None:
        """Every tab with its Workspace and whether the tab bar shows it; None when kitty has no OS window."""
        ...

    def focus_tab(self, tab_id: int) -> None:
        """Make the tab `tab_id` the active one, focusing its active window."""
        ...

    def move_active_tab(self, direction: Direction) -> None:
        """kitty's own `move_tab_forward` (NEXT) or `move_tab_backward` (PREVIOUS) on the active tab."""
        ...


def move_active_tab(tab_bar: TabBar, direction: Direction) -> None:
    """Move the active tab one step in `direction` as the module docstring says; nothing happens with one tab shown."""
    state = tab_bar.state()
    if state is None:
        return
    focused = state.active
    for planned in plan_move(state, direction):
        move = planned
        if planned.tab_id != focused:
            tab_bar.focus_tab(planned.tab_id)
            focused = planned.tab_id
            if not _sees(tab_bar, state):
                tab_bar.focus_tab(state.active)
                focused = state.active
                move = TabMove(state.active, Direction(-planned.direction.value))
        tab_bar.move_active_tab(move.direction)
    if focused != state.active:
        tab_bar.focus_tab(state.active)


def _sees(tab_bar: TabBar, planned: TabBarState) -> bool:
    """The tab bar shows the same tabs as it did when the move was planned."""
    now = tab_bar.state()
    return now is not None and set(now.shown_ids) == set(planned.shown_ids)

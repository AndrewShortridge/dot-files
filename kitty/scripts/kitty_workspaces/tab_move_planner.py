"""Move planner: how to move the active tab one step along the filtered tab bar without changing Workspace order. Pure.

kitty's own `move_tab_forward`/`move_tab_backward` (kitty 0.51.1 tabs.py
`TabManager.move_tab`) look only at the tabs the tab bar shows (kitty.conf
`tab_bar_filter`): the active tab trades places with the next shown tab,
wrapping from the last shown tab to the first. It lands directly after (or
before) that tab, so it is carried past every hidden tab between them. When
the active tab belongs to a Workspace and a hidden tab lies in between, that
can renumber the Workspaces: in `[alpha | beta | beta | gamma | sh]` on the
one-tab Workspace alpha, the bar shows `[alpha | sh]`, and moving alpha
forward gives `[beta | beta | gamma | sh | alpha]`, Workspace order
`beta, gamma, alpha`.

The planner keeps the bar's result and Workspace order both. It splits the
move into trades of two tabs side by side in the bar (one trade, or one per
other shown tab when the move wraps). A trade that would carry a Workspace's
tab past hidden tabs moves the other tab of the two the other way instead
when that one is a tab of no Workspace, so the bar ends the same and no
Workspace's tab passes another's. In the example, `sh` moves backward:
`[sh | alpha | beta | beta | gamma]`. Two Workspace tabs side by side across
hidden tabs (a Workspace whose tabs are not together, or two Workspaces
shown at once) trade by whichever move keeps Workspace order, kitty's own
first. When no trade needs the other tab, the plan is kitty's own move.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from kitty_workspaces.workspace_order import Direction


@dataclass(frozen=True, slots=True)
class BarTab:
    tab_id: int
    workspace: str | None
    """Name of the Workspace the tab belongs to; None when it belongs to none."""
    shown: bool
    """The tab bar shows it (the active tab always is)."""


@dataclass(frozen=True, slots=True)
class TabBarState:
    tabs: tuple[BarTab, ...]
    """Every tab of the OS window in tab order, shown or hidden."""
    active: int
    """The active tab's id; that tab is shown."""

    @property
    def shown_ids(self) -> tuple[int, ...]:
        """The tab bar: the shown tabs' ids in tab order."""
        return tuple(tab.tab_id for tab in self.tabs if tab.shown)


@dataclass(frozen=True, slots=True)
class TabMove:
    """kitty's own move of the tab `tab_id`, made active first, one step in `direction` along the tab bar."""

    tab_id: int
    direction: Direction


def plan_move(state: TabBarState, direction: Direction) -> tuple[TabMove, ...]:
    """The kitty moves that move the active tab one step in `direction`, in order; none when the bar shows one tab.

    Each move but kitty's own single move trades two tabs side by side in the bar, without wrapping.
    """
    shown = [tab for tab in state.tabs if tab.shown]
    if len(shown) < 2:
        return ()
    active = next(tab for tab in shown if tab.tab_id == state.active)
    partners, active_direction = _trades(shown, shown.index(active), direction)
    tabs = state.tabs
    moves: list[TabMove] = []
    for partner in partners:
        move = _trade(tabs, active, partner, active_direction)
        tabs = kitty_move(tabs, move)
        moves.append(move)
    if all(move.tab_id == active.tab_id for move in moves):
        return (TabMove(active.tab_id, direction),)
    return tuple(moves)


def kitty_move(tabs: Sequence[BarTab], move: TabMove) -> tuple[BarTab, ...]:
    """`tabs` after kitty's own move `move`, as kitty 0.51.1 makes it (tabs.py `TabManager.move_tab`).

    The moving tab goes to the place of the next shown tab in `move.direction`, wrapping
    around the shown tabs; every tab from there up to its old place shifts one step towards it.
    """
    shown = [tab for tab in tabs if tab.shown]
    if len(shown) < 2:
        return tuple(tabs)
    moving = next(tab for tab in tabs if tab.tab_id == move.tab_id)
    target = shown[(shown.index(moving) + move.direction.value) % len(shown)]
    rest = [tab for tab in tabs if tab is not moving]
    rest.insert(list(tabs).index(target), moving)
    return tuple(rest)


def workspace_order(tabs: Sequence[BarTab]) -> tuple[str, ...]:
    """The Workspaces in Workspace order: the order of each Workspace's first tab."""
    return tuple(dict.fromkeys(tab.workspace for tab in tabs if tab.workspace is not None))


def _trades(shown: Sequence[BarTab], index: int, direction: Direction) -> tuple[list[BarTab], Direction]:
    """The shown tabs the active tab (at `index` among them) trades places with, in turn, and the way it moves in each.

    Without wrapping, that is its neighbour in `direction`. Wrapping forward, the last tab passes every other shown
    tab backward, nearest first, to become the first; wrapping backward, the first tab passes them forward.
    """
    neighbour = index + direction.value
    if 0 <= neighbour < len(shown):
        return [shown[neighbour]], direction
    if direction is Direction.NEXT:
        return list(reversed(shown[:index])), Direction.PREVIOUS
    return list(shown[index + 1 :]), Direction.NEXT


def _trade(tabs: Sequence[BarTab], active: BarTab, partner: BarTab, active_direction: Direction) -> TabMove:
    """The move that trades the places of `active` and `partner`, side by side in the bar, as the module docstring says."""
    own = TabMove(active.tab_id, active_direction)
    if active.workspace is None or not _hidden_between(tabs, active, partner):
        return own
    other = TabMove(partner.tab_id, Direction.PREVIOUS if active_direction is Direction.NEXT else Direction.NEXT)
    if partner.workspace is None:
        return other
    order = workspace_order(tabs)
    keeps_order = workspace_order(kitty_move(tabs, own)) == order
    return other if not keeps_order and workspace_order(kitty_move(tabs, other)) == order else own


def _hidden_between(tabs: Sequence[BarTab], first: BarTab, second: BarTab) -> bool:
    start, end = sorted((list(tabs).index(first), list(tabs).index(second)))
    return any(not tab.shown for tab in tabs[start + 1 : end])

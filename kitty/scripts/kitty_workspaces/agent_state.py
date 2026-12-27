"""Agent entries and the state fold: the one roll-up of Agent states, for a Workspace or anything holding Agents. Pure.

An Agent entry is a plain value per Agent, never a kitty window: what its
window last reported (kitty_workspaces_agents) and where that window is. The
fold takes entries, so Agents from elsewhere can join later as more entries.
It gives the most urgent Agent state among them, in kitty's order (blocked,
error, done, working, idle), and how many entries are in it, the rule
kitty's tab symbol applies per tab (`program_status.combined_status_symbol`).
`idle`, and no entry at all, fold to nothing: no mark.

A Waiting agent is an Agent in one of WAITING_STATES (`blocked`, `error`,
`done`): it wants you.

The go-to port (AgentGoTo) is "go to this Agent", whatever goes there: the
Agent picker, Next waiting agent and a click on a waiting notification today,
its one implementation the Window picker's way of going to a window
(pickers.windows.WindowGoTo).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final, Protocol

from kitty_workspaces_agents import AgentRecord, AgentState

WAITING_STATES: Final = frozenset({AgentState.BLOCKED, AgentState.ERROR, AgentState.DONE})
"""The Agent states of a Waiting agent."""


@dataclass(frozen=True, slots=True)
class AgentEntry:
    """One Agent: the most urgent record its window holds, and where that window is."""

    agent_id: str
    """Opaque; unique among the entries folded together."""
    record: AgentRecord
    window_id: int
    tab_id: int
    workspace: str | None
    """The Workspace of the window's tab; None when it belongs to none."""
    entered: float | None = field(default=None, kw_only=True)
    """When the Agent entered its state, on the Agent table's clock (kitty_workspaces_agents.agent_clock); None when no
    time is known. The fold does not read it; the waiting order (kitty_workspaces.waiting_order) does."""


@dataclass(frozen=True, slots=True)
class AgentMark:
    """The fold of some Agent entries: their most urgent Agent state, never `idle`, and how many are in it (1 or more)."""

    state: AgentState
    count: int


class AgentGoTo(Protocol):
    """The go-to port: going to an Agent of this kitty."""

    def go_to(self, agent: AgentEntry) -> bool:
        """Focus `agent`'s window, raising its tab and OS window, and switch to its Workspace when that is not the one
        shown; False, with nothing focused or switched, when the window has closed."""
        ...


def window_entry(
    window_id: int, record: AgentRecord, tab_id: int, workspace: str | None, *, entered: float | None = None
) -> AgentEntry:
    """The Agent of window `window_id` of this kitty, in tab `tab_id` of `workspace`, holding `record`, in its state
    since `entered` (None when not known)."""
    return AgentEntry(str(window_id), record, window_id, tab_id, workspace, entered=entered)


def fold(entries: Iterable[AgentEntry]) -> AgentMark | None:
    """The most urgent Agent state of `entries` and how many are in it; None when there are none, or only `idle`."""
    most_urgent, count = AgentState.IDLE, 0
    for entry in entries:
        state = entry.record.state
        if state > most_urgent:
            most_urgent, count = state, 1
        elif state == most_urgent:
            count += 1
    return None if most_urgent == AgentState.IDLE else AgentMark(most_urgent, count)

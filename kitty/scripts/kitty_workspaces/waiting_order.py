"""The waiting order: Agent entries in the order they want you, the one order the Agent picker lists. Pure.

`blocked` Agents come first: a blocked Agent is stalled mid-task and usually
takes one key to release, so it comes before any finished one, whatever
their ages. Then `error` and `done` Agents together, then `working` ones,
then `idle` ones. Within each of these groups the longest wait comes first
(the earliest time the Agent entered its state, AgentEntry.entered), an Agent
with no time after those with one, and equal places keep the order given (for
the Agent picker, kitty's order of windows). One rule for every group, so
`working` and `idle` Agents are ordered by age too.

kitty ranks `error` over `done` (its URGENCY, AgentState's numbering); the
waiting order does not, so it maps each Agent state to its group rather than
reading AgentState's order.

Next waiting agent walks the order from the Target window
(next_waiting_agent): it goes to the first Waiting agent after the Target
window, wrapping at the end, and to the first of the order when the Target
window is not a Waiting agent. The walk keeps nothing between presses: the
Target window, where the last press went, is all it needs to move on, so a
`blocked` Agent you defer comes round again each lap, and a `done` or `error`
one, Seen once you have been there and so no longer a Waiting agent, starts
the walk from the top. The Target window is never chosen, even when it is the
only Waiting agent: a blocked Agent stays blocked when you are in it, so the
Command would otherwise land where you already are.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final

from kitty_workspaces_agents import AgentState

from kitty_workspaces.agent_state import WAITING_STATES, AgentEntry

_GROUP: Final[Mapping[AgentState, int]] = {
    AgentState.BLOCKED: 0,
    AgentState.ERROR: 1,
    AgentState.DONE: 1,
    AgentState.WORKING: 2,
    AgentState.IDLE: 3,
}
"""Each Agent state's group in the waiting order, the first group first."""


def waiting_order(entries: Iterable[AgentEntry]) -> tuple[AgentEntry, ...]:
    """`entries` in the waiting order; entries in equal places keep the order given."""
    return tuple(sorted(entries, key=_place))


def next_waiting_agent(order: Iterable[AgentEntry], target_window_id: int) -> AgentEntry | None:
    """The Waiting agent the walk over `order`, the waiting order, goes to from the Target window `target_window_id`:
    the first after the Target window, wrapping at the end; the first of `order` when the Target window is not a
    Waiting agent; never the Target window; None when no other Waiting agent is in `order`."""
    first: AgentEntry | None = None
    past_target = False
    for entry in order:
        if entry.record.state not in WAITING_STATES:
            continue
        if entry.window_id == target_window_id:
            past_target = True
        elif past_target:
            return entry
        elif first is None:
            first = entry
    return first


def _place(entry: AgentEntry) -> tuple[int, bool, float]:
    entered = entry.entered
    return (_GROUP[entry.record.state], entered is None, 0.0 if entered is None else entered)

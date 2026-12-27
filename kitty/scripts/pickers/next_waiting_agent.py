"""Next waiting agent: the Command that goes to the next Waiting agent of this kitty after the Target window.

`ctrl+space a` runs it, a leaf of the Chord spec, as the Picker kitten's
NEXT_WAITING_AGENT argument (scripts/picker_kitten.py), so it shares the
launcher copy the Pickers and the start-up warm-up already loaded and a key
press pays no import. It opens no window of its own but the Agent picker,
when nothing else waits, and runs in kitty's process: it reads the Agent
table (kitty_workspaces_agents.PROCESS_AGENTS,
ADR-0006) and kitty's windows as the Agent picker reads them (agents.agents:
every window of every OS window of this kitty holding a record, docks
included, in the waiting order), walks it from the Target window
(kitty_workspaces.waiting_order.next_waiting_agent), and goes to the Waiting
agent the walk chooses through the go-to port
(kitty_workspaces.agent_state.AgentGoTo, windows.WindowGoTo): it focuses the
window, raising its tab and OS window, and switches to its Workspace when that
is not the one shown. It starts no process and forks nothing: the Workspace
switch is a remote-control command run in kitty's process
(workspaces.workspaces_port), and no window's directory is read.

Pressed again it moves on: the window it went to is the next press's Target
window, so a `blocked` Agent you defer is passed over, not returned to, and
comes round again each lap. Nothing is kept between presses. The Target
window is never the destination, even when it is the only `blocked` Agent: a
blocked Agent stays blocked while you are in it. With no other Waiting agent,
none at all or only the Target window, it opens the Agent picker over the
Target window through the launcher, as its own chord does (the opener the
launcher gives it: this module cannot import the launcher, which imports it),
so the key always does something and the Picker shows why nothing moved.
When the window it picked is being destroyed as it goes, it does nothing and
shows nothing: another Agent did wait.

Nothing here clears a mark. Going to a `done` or `error` Agent focuses its
window, which kitty counts Seen (its program status rule) and drops the
record; a `blocked` one stays marked until its agent reports something else.
The Leader chord's own key press is Seen too, so by the time the Command runs
the Target window can only still be waiting when it is `blocked`: from a
`done` or `error` Agent just gone to, the walk starts from the first again.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Final, Protocol, runtime_checkable

from kitty_workspaces.agent_state import AgentEntry, AgentGoTo
from kitty_workspaces.waiting_order import next_waiting_agent
from kitty_workspaces_agents import PROCESS_AGENTS, AgentRecord

from pickers.agents import agents
from pickers.source import missing_internals
from pickers.windows import FOCUSING, LISTING, Going, TabManager, WindowGoTo
from pickers.workspaces import REMOTE_CONTROL, RemoteControlled, workspaces_port

NEXT_WAITING_AGENT: Final = "next-waiting-agent"
"""The Picker kitten's argument that runs the Command."""
RELIED_ON_BY: Final = "next waiting agent (scripts/pickers/next_waiting_agent.py)"
"""How a KittyInternalsMissing raised by in_kitty names what needs the internal."""


class AgentReads(Protocol):
    """The Agent table as the Command reads it (kitty_workspaces_agents.AgentTable)."""

    @property
    def held(self) -> Mapping[int, AgentRecord]:
        """The most urgent record of each window holding one, by window id."""
        ...

    @property
    def entered(self) -> Mapping[int, float]:
        """When each window of `held` entered its state, on the Agent table's clock; missing when not known."""
        ...


@runtime_checkable
class Reaching(Going, RemoteControlled, Protocol):
    """kitty's Boss as the Command goes to an Agent: it lists its tab managers, finds and focuses windows, and runs
    remote-control commands."""


def go_to_next(
    go_to: AgentGoTo,
    table: AgentReads,
    tab_managers: Iterable[TabManager],
    target_window_id: int,
    open_agent_picker: Callable[[], None],
) -> AgentEntry | None:
    """Go through `go_to` to the Waiting agent the walk (kitty_workspaces.waiting_order.next_waiting_agent) chooses
    from the Target window `target_window_id` in the waiting order of the windows of `tab_managers` holding a record in
    `table`; the Agent gone to. None when no Waiting agent other than the Target window exists, after
    `open_agent_picker` has opened the Agent picker over the Target window; None too when the chosen Agent's window is
    being destroyed (nothing gone to, nothing opened, nothing shown)."""
    found = next_waiting_agent(agents(tab_managers, table.held, table.entered), target_window_id)
    if found is None:
        open_agent_picker()
        return None
    return found if go_to.go_to(found) else None


def in_kitty(boss: object, target_window_id: int, open_agent_picker: Callable[[], None]) -> None:
    """Run the Command in the running kitty over its Agent table, from the Target window `target_window_id`, opening
    the Agent picker through `open_agent_picker` when no other Agent waits (go_to_next).

    Raises KittyInternalsMissing when kitty's Boss cannot list its tab managers, find or focus a window or run
    remote-control commands.
    """
    if not isinstance(boss, Reaching):
        raise missing_internals(boss, (LISTING, FOCUSING, REMOTE_CONTROL), RELIED_ON_BY)
    go_to = WindowGoTo(boss, workspaces_port(boss), target_window_id)
    _ = go_to_next(go_to, PROCESS_AGENTS, boss.all_tab_managers, target_window_id, open_agent_picker)

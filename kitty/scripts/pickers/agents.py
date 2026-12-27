"""The Agent picker's Picker source: every Agent of this kitty, across all Workspaces and OS windows, with its state.

It reads the Agent table (kitty_workspaces_agents.PROCESS_AGENTS: kitty's
program status records, which the Workspace watcher follows in kitty's
process, ADR-0006) and kitty's windows as the Window picker reads them
(pickers.windows): every window of every OS window holding a record is a row,
docks included, and so is every coding agent at rest (below). A row is
`tab › window title · cwd`, as the Window picker
draws it, with two cells on the right, both searched: the state cell, the
Agent state's word, kitty's own (`blocked`, `error`, `done`, `working`,
`idle`), and how long the Agent has been in it, from the time the Agent table
stamped (`blocked 4m`: seconds under a minute, minutes under an hour, then
hours and minutes; the word alone for an Agent with no time and for an `idle`
one, so an Agent at rest reads the same with a record or none), and the window's
Workspace, its tab's (tab_workspace). The clock is read once, when the Picker
opens, so the durations do not tick while it is open; the word comes first, so
typing it still filters. A window docked to the OS window rather
than a tab belongs to no one tab (kitty's `WindowList.iter_tab_windows`), so
to no Workspace. The selected row's footer says what the Agent wants: for a
`blocked` Agent the kind of block kitty kept (`permission`, `question`,
`auth`), then the Agent's own message, as one field, which the Picker cuts
first; then the reporting app's name; then, as the Window picker ends its
footer, the window's id and its full directory, kept whole. A part the Agent
did not report (or a message of blanks) is left out, so no empty field or
separator stands in its place. The kind never enters the state cell: a
`blocked` row always reads `blocked`. The message is plain text: kitty refuses
a report holding a control character, and the Picker draws any it is given as
`�`. Rows come in the waiting order (kitty_workspaces.waiting_order);
equal places keep kitty's order of windows. A row's frecency is its place in
this order, so equally good matches keep it, as the Window picker's rows keep
theirs.

A coding agent at rest often holds no record: omp's `done` is gone once Seen,
while a Claude at rest holds `idle`. So, when the Picker opens, each window
holding no record is looked up: the command line of the process in the
foreground of its terminal (kitty_objects.foreground_argv: `tcgetpgrp` on
kitty's `child.child_fd`, then `/proc/<pid>/cmdline`; else its first
process's), matched against the Resumable programs' coding agents
(resumable_programs.coding_agent), past a script runtime as a snapshot looks.
A window running one is a row reading `idle`, after every row holding a
record, in kitty's order of windows; its footer names the agent's program
(`omp`) where a record names its app. An agent that exited back to its shell
leaves the shell in the foreground, so its window is not listed. The command
lines the watcher stores per window cannot tell: omp's own prompt marks at
rest end its stored command while it runs, an agent restored as its window's
own program reports none, and a shell without shell integration reports
nothing. The rules are read at each open; with their file missing or
unreadable, the reason goes to kitty's stderr and no window is looked up. The
lookup is the Picker's alone: the Sidebar's marks and the tab bar follow
records only. With nothing in the table and no coding agent in the rules no
window is read, and the Picker opens on its empty state.

Running a row goes to its Agent through the go-to port
(kitty_workspaces.agent_state.AgentGoTo), whose one implementation is the
Window picker's way of going to a window (windows.WindowGoTo): it focuses the
window, raising its tab and OS window, and switches to its Workspace when that
is not the one shown. A window closed while the Picker was open fails the run
with `window <id> is gone`, as in the Window picker, before anything is
focused or switched. No usage is stored, since window ids do not survive a
restart.

kitty sees the Target window take the Leader chord's key press, which is
Seen: its own `done` or `error` is gone before the Picker lists, so the
Agent picker opened by `ctrl+space shift+a` never lists the window it was
opened over as `done` or `error`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kitty_float.host import KittyInternalsMissing, KittyWindow
from kitty_workspaces.agent_state import AgentEntry, AgentGoTo, window_entry
from kitty_workspaces.kitty_objects import foreground_argv
from kitty_workspaces.resumable_programs import ResumableRules, coding_agent, load_rules
from kitty_workspaces.waiting_order import waiting_order
from kitty_workspaces_agents import PROCESS_AGENTS, AgentRecord, AgentState, agent_clock

from pickers.protocol import Field, Row
from pickers.source import RELIED_ON_BY, Opening, PickerBoss, missing_internals
from pickers.windows import (
    FOCUSING,
    LISTING,
    Going,
    ListedTab,
    ListedWindow,
    Listing,
    TabManager,
    WindowGoTo,
    tab_title,
    tab_workspace,
    window_footer,
    window_gone,
    window_title,
    workspace_cells,
)
from pickers.workspaces import workspaces_port

TITLE: Final = "Agent picker"
PLACEHOLDER: Final = "Go to an agent…"
KIND_SEPARATOR: Final = " · "
"""Between a `blocked` Agent's kind and its message in the footer's first field."""
NO_RULES: Final = "the Agent picker lists no coding agent at rest"
"""What a missing or unreadable rules file means to the Agent picker, said on kitty's stderr."""
FOREGROUND: Final = "Child.child_fd/Child.pid"
"""The part of kitty's window the lookup of coding agents at rest reads."""

Running = Callable[[ListedWindow], Sequence[str] | None]
"""The command line of the process in the foreground of a window's terminal; None when it cannot be read."""


@dataclass(frozen=True, slots=True)
class AtRest:
    """How the Agent picker finds coding agents at rest: the Resumable programs' `rules`, matched against what each
    window is `running`."""

    rules: ResumableRules
    running: Running

    def agent(self, window: ListedWindow) -> str | None:
        """The coding agent `window` runs, its program's basename; None for any other program, or none known."""
        argv = self.running(window)
        return None if argv is None else coding_agent(argv, self.rules)


def foreground(window: ListedWindow) -> tuple[str, ...] | None:
    """The command line of the process in the foreground of `window`'s terminal, else of its first process; None when
    neither can be read. Raises KittyInternalsMissing when kitty's window has no `child.child_fd` or `child.pid`."""
    try:
        return foreground_argv(window.child)
    except AttributeError as error:
        raise KittyInternalsMissing(FOREGROUND, RELIED_ON_BY) from error


def at_rest_record(agent: str) -> AgentRecord:
    """What a window running coding agent `agent` and holding no record is listed as: `idle`, from `agent`."""
    return AgentRecord(AgentState.IDLE, None, "", "", agent)


@dataclass(frozen=True, slots=True)
class Listed:
    """One Agent as the Agent picker lists it."""

    agent: AgentEntry
    tab_title: str
    title: str
    """The window's title."""
    cwd: str | None


def state_word(state: AgentState) -> str:
    """The Agent state's word, kitty's own."""
    return state.name.lower()


def duration(seconds: float) -> str:
    """`seconds` in its largest whole units, compact: seconds under a minute (`59s`), minutes under an hour (`4m`), then
    hours and minutes (`1h5m`)."""
    whole = int(seconds)
    if whole < 60:
        return f"{whole}s"
    if whole < 3600:
        return f"{whole // 60}m"
    return f"{whole // 3600}h{whole % 3600 // 60}m"


def state_cell(agent: AgentEntry, now: float) -> str:
    """The Agent's state word and how long it has been in it at `now` (`blocked 4m`); the word alone with no time, and
    for an `idle` Agent, so one at rest reads the same with a record or none."""
    word = state_word(agent.record.state)
    if agent.entered is None or agent.record.state is AgentState.IDLE:
        return word
    return f"{word} {duration(now - agent.entered)}"


def agent_footer(agent: AgentEntry, cwd: str | None) -> tuple[Field, ...]:
    """The Agent's footer: for a `blocked` Agent its kind then its message, joined in one field the Picker cuts first;
    the reporting app's name; then the window's id and its directory `cwd`, as the Window picker shows them. A part the
    Agent did not report is left out."""
    record = agent.record
    kind = record.kind if record.state is AgentState.BLOCKED else None
    said = KIND_SEPARATOR.join(part for part in (kind, record.msg.strip()) if part)
    reported = (Field(text) for text in (said, record.app) if text)
    return (*reported, *window_footer(agent.window_id, cwd))


def listing(
    tab_managers: Iterable[TabManager],
    held: Mapping[int, AgentRecord],
    entered: Mapping[int, float],
    at_rest: AtRest,
) -> tuple[Listed, ...]:
    """Every window of every OS window holding a record in `held`, docks included, in its state since its time in
    `entered` (none when missing), in the waiting order (equal places in kitty's order of windows); then every window
    holding none that runs a coding agent, as `at_rest` finds it, `idle` with no time, in kitty's order of windows. No
    window is read when nothing is held and the rules name no coding agent."""
    looked_up = at_rest if at_rest.rules.agents else None
    if not held and looked_up is None:
        return ()
    found = [
        item for manager in tab_managers for tab in manager for item in _tab_listing(tab, held, entered, looked_up)
    ]
    recorded = {item.agent.agent_id: item for item in found if item.agent.window_id in held}
    return (
        *(recorded[agent.agent_id] for agent in waiting_order(item.agent for item in recorded.values())),
        *(item for item in found if item.agent.window_id not in held),
    )


def agents(
    tab_managers: Iterable[TabManager], held: Mapping[int, AgentRecord], entered: Mapping[int, float]
) -> tuple[AgentEntry, ...]:
    """The Agents holding a record that `listing` lists, without their titles or directories: every window of every
    OS window holding a record in `held`, docks included, in the waiting order; no window is read when nothing is
    held."""
    if not held:
        return ()
    return waiting_order(
        entry for manager in tab_managers for tab in manager for entry, _ in _tab_agents(tab, held, entered, None)
    )


def _tab_listing(
    tab: ListedTab, held: Mapping[int, AgentRecord], entered: Mapping[int, float], at_rest: AtRest | None
) -> Iterator[Listed]:
    title = tab_title(tab)
    for entry, window in _tab_agents(tab, held, entered, at_rest):
        yield Listed(entry, title, window.title, window.child.current_cwd)


def _tab_agents(
    tab: ListedTab, held: Mapping[int, AgentRecord], entered: Mapping[int, float], at_rest: AtRest | None
) -> Iterator[tuple[AgentEntry, ListedWindow]]:
    """The Agent of each window of `tab` holding a record in `held`, and, with `at_rest`, of each holding none that
    runs a coding agent, with its window."""
    windows = tab.windows
    agents_of = [(window, agent) for window in windows if (agent := _window_agent(window, held, entered, at_rest))]
    if not agents_of:
        return
    workspace = tab_workspace(tab)
    in_tab = {window.id for window in windows.iter_tab_windows()}
    for window, (record, since) in agents_of:
        yield window_entry(window.id, record, tab.id, workspace if window.id in in_tab else None, entered=since), window


def _window_agent(
    window: ListedWindow, held: Mapping[int, AgentRecord], entered: Mapping[int, float], at_rest: AtRest | None
) -> tuple[AgentRecord, float | None] | None:
    """The record `window` holds in `held` and its time in `entered`; else, with `at_rest`, `idle` with no time when
    it runs a coding agent; else None."""
    record = held.get(window.id)
    if record is not None:
        return record, entered.get(window.id)
    agent = None if at_rest is None else at_rest.agent(window)
    return None if agent is None else (at_rest_record(agent), None)


class AgentPicker:
    """The Agent picker's rows and how they run: the Agents `listed`, going to one through the go-to port `go_to`, their
    durations as at `now`."""

    def __init__(self, go_to: AgentGoTo, listed: tuple[Listed, ...], home: str, now: float) -> None:
        self._go_to = go_to
        self._listed = listed
        self._home = home
        self._now = now

    def rows(self) -> tuple[Row, ...]:
        count = len(self._listed)
        return tuple(
            Row(
                window_title(listed.tab_title, listed.title, listed.cwd, self._home),
                cells=(
                    Field(state_cell(listed.agent, self._now), search=True),
                    *workspace_cells(listed.agent.workspace),
                ),
                footer=agent_footer(listed.agent, listed.cwd),
                frecency=count - place,
            )
            for place, listed in enumerate(self._listed)
        )

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        """Go to the row's Agent, switching to its Workspace when that is not the one shown; raises RunFailed when its
        window has closed."""
        agent = self._listed[row].agent
        if not self._go_to.go_to(agent):
            raise window_gone(agent.window_id)

    def usage_key(self, row: int) -> None:
        """No run is recorded: window ids do not survive a restart."""


def picker(
    opening: Opening,
    held: Mapping[int, AgentRecord],
    entered: Mapping[int, float],
    clock: Callable[[], float],
    at_rest: AtRest,
) -> AgentPicker:
    """The Agent picker over the Agents `held` (the Agent table's records by window id), in their states since
    `entered` (its times, on `clock`), and the coding agents at rest `at_rest` finds, in the running kitty's windows,
    for the opening's Target window; `clock` is read once, now, so the durations stay as at the open.

    Raises KittyInternalsMissing when kitty's Boss cannot list its tab managers, find or focus a window or run
    remote-control commands, or when `at_rest` cannot read a window's foreground process.
    """
    boss = opening.boss
    if not isinstance(boss, Listing):
        raise missing_internals(boss, (LISTING,))
    if not isinstance(boss, Going):  # it lists (above), so it cannot find or focus a window
        raise missing_internals(boss, (FOCUSING,))
    go_to = WindowGoTo(boss, workspaces_port(boss), opening.target_window_id)
    return AgentPicker(go_to, listing(boss.all_tab_managers, held, entered, at_rest), str(Path.home()), clock())


def source(opening: Opening) -> AgentPicker:
    """The Agent picker over this kitty's Agent table, on its clock, and the coding agents at rest its windows'
    foreground processes run, by the Resumable programs' rules read now (picker)."""
    at_rest = AtRest(load_rules(consequence=NO_RULES), foreground)
    return picker(opening, PROCESS_AGENTS.held, PROCESS_AGENTS.entered, agent_clock, at_rest)

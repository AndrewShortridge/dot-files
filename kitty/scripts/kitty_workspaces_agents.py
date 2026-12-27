"""The Agent table of one kitty process: each window's Agent state, derived from kitty's program status records.

kitty 0.51.1 keeps every program's OSC 7501 reports as program status records,
per window, and clears them itself: `done` and `error` once the window is Seen,
`idle`, `working` and `blocked` at the next prompt mark or when the program
exits. On every change, its own clears included, it calls the global watcher's
`on_program_status_change` with the window's whole list of records. The
refresh watcher (kitty_workspaces_watcher) hands each list to `reported`, and
each closed window to `closed`, since closing a window tells no program status
change. So the table follows kitty's records and nothing else (ADR-0006): per
window, the most urgent record, in kitty's order (blocked, error, done,
working, idle), sub-records included, whatever program reports it
(`most_urgent`, which the Sidebar's own read of kitty applies to the same
lists as `ls` lists them: kitty_workspaces.kitty_snapshot). A window whose
records are all gone holds nothing. kitty's records carry no time, so
the table stamps one per window, on the clock its caller passes `reported`
(agent_clock in kitty): the time the window entered its Agent state. It
restarts on a change of state and on nothing else (a changed message, kind or
progress keeps it), and goes with the window's record, on a clear and on
close. The Agent picker shows it (pickers.agents). The row step reads the table
(kitty_workspaces.sidebar_push), which folds it per Workspace
(kitty_workspaces.agent_state). `reported` also answers with the window's
change of Agent state, if any, which the watcher hands to the waiting
notification (kitty_workspaces.waiting_notification). While a window's
waiting notification is up, the table holds kitty's id of it beside the
state and the time (`notified`), and hands it back once: with the window's
next change of state, which the waiting notification withdraws or replaces,
or on close, when the watcher withdraws it.

A record this module cannot read (a kitty upgrade that changed what the
watcher is told) is left out: the reason goes to kitty's stderr once, and the
table never holds a state it could not read (ADR-0002).

Why this module sits beside the watcher and not in the kitty_workspaces
package: see kitty_workspaces_recency. kitten_loading imports
kitty_workspaces afresh for each kitten, but this module only once, with the
watcher, so PROCESS_AGENTS is the one table the watcher writes, and its value
types are the one copy every reader compares. Like the watcher, a change to
this file takes effect after a kitty restart. A reload of kitty's config keeps
the table: kitty runs no watcher file again then, and a second run of the
watcher file would still import this module from sys.modules
(test_live_config_reload).
"""

from __future__ import annotations

import enum
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, cast


class AgentState(enum.IntEnum):
    """An Agent state, numbered as kitty ranks them (`program_status.URGENCY`): the higher, the more urgent."""

    IDLE = 0
    WORKING = 1
    DONE = 2
    ERROR = 3
    BLOCKED = 4


_STATES: Final[Mapping[str, AgentState]] = {state.name.lower(): state for state in AgentState}
"""Each Agent state by the word kitty uses for it."""


@dataclass(frozen=True, slots=True)
class AgentRecord:
    """A window's most urgent program status record, as kitty lists it."""

    state: AgentState
    kind: str | None
    """What a `blocked` program waits for, in kitty's word (`permission`, `question`, `auth`); None when not said."""
    msg: str
    title: str
    app: str
    """The reporting program, its root record's when a sub-record names none; '' when not said."""


@dataclass(frozen=True, slots=True)
class StateChange:
    """A window's Agent state moving to another: the state it had and the record it now holds; None for none."""

    was: AgentState | None
    record: AgentRecord | None
    notification: int | None = None
    """kitty's id of the waiting notification up for the state the window left, handed back with this change (the
    table holds it no longer); None for none."""


class AgentTable:
    """The Agent state of each window of one kitty, by window id: the most urgent record kitty holds for it."""

    def __init__(self) -> None:
        self._held: dict[int, AgentRecord] = {}
        self._entered: dict[int, float] = {}
        self._notified: dict[int, int] = {}
        self._said_unreadable = False

    @property
    def held(self) -> Mapping[int, AgentRecord]:
        """The most urgent record of each window holding one; it follows later reports."""
        return MappingProxyType(self._held)

    @property
    def entered(self) -> Mapping[int, float]:
        """When each window holding a record entered its Agent state, on the clock `reported` was given; the same
        windows as `held`, and it follows later reports."""
        return MappingProxyType(self._entered)

    def reported(self, window_id: int, records: object, now: float) -> StateChange | None:
        """kitty told the watcher window `window_id` now holds `records` (its `program_status` list); [] for none.
        `now` is the time it was told, on the caller's clock: the window entered its state then, if it changed.

        Its change of Agent state, handing back the id of its waiting notification up, if any; None when the state
        stayed, whatever else changed (message, kind, progress).
        """
        record = most_urgent(records, self._unreadable)
        if record is None:
            before = self._held.pop(window_id, None)
            self._entered.pop(window_id, None)
        else:
            before = self._held.get(window_id)
            self._held[window_id] = record
        was = None if before is None else before.state
        state = None if record is None else record.state
        if was == state:
            return None
        if record is not None:
            self._entered[window_id] = now
        return StateChange(was, record, self._notified.pop(window_id, None))

    def notified(self, window_id: int, notification: int) -> None:
        """Window `window_id` has kitty's waiting notification `notification` up; its next change of state, or its
        close, hands it back once."""
        self._notified[window_id] = notification

    def closed(self, window_id: int) -> int | None:
        """Window `window_id` closed: its records, and the time it entered its state, went with it. The id of its
        waiting notification up, handed back; None for none."""
        self._held.pop(window_id, None)
        self._entered.pop(window_id, None)
        return self._notified.pop(window_id, None)

    def _unreadable(self, reason: str) -> None:
        """Say why a record was left out on kitty's stderr, once."""
        if self._said_unreadable:
            return
        self._said_unreadable = True
        print(
            f"kitty_workspaces_agents: kitty's program status records changed ({reason}); "
            "records this module cannot read are left out of the Agent states",
            file=sys.stderr,
        )


def most_urgent(records: object, unreadable: Callable[[str], None]) -> AgentRecord | None:
    """The most urgent of `records`, a window's whole `program_status` list as kitty 0.51.1 tells the watcher and lists
    it in `ls` (`ProgramStatus.as_list`); None for none. Each record this module cannot read is left out, the reason
    told to `unreadable`."""
    if not isinstance(records, list):
        unreadable(f"the program status is {type(records).__name__}, not a list")
        return None
    found = None
    for value in cast("Sequence[object]", records):
        try:
            record = _record(value)
        except ValueError as error:
            unreadable(str(error))
            continue
        # A tie goes to the record listed later: kitty lists them least recently changed first, and shows the latest.
        if found is None or record.state >= found.state:
            found = record
    return found


def _record(value: object) -> AgentRecord:
    """The record `value`, as kitty 0.51.1 lists it (`Record.as_dict`); ValueError naming what is not as expected."""
    if not isinstance(value, dict):
        raise ValueError(f"a record is {type(value).__name__}, not a dict")
    fields = cast("Mapping[str, object]", value)
    word = fields.get("state")
    state = _STATES.get(word) if isinstance(word, str) else None
    if state is None:
        raise ValueError(f"a record's state is {word!r}, not one of {', '.join(_STATES)}")
    kind = fields.get("kind")
    if kind is not None and not isinstance(kind, str):
        raise ValueError(f"a record's kind is {kind!r}, not a string or None")
    return AgentRecord(state, kind, _text(fields, "msg"), _text(fields, "title"), _text(fields, "app"))


def _text(fields: Mapping[str, object], key: str) -> str:
    value = fields.get(key)
    if not isinstance(value, str):
        raise ValueError(f"a record's {key} is {value!r}, not a string")
    return value


def agent_clock() -> float:
    """The clock the Agent table's times are on in kitty, its watcher stamping and its readers measuring: seconds
    since boot, suspend included (CLOCK_BOOTTIME), so an Agent done before a suspend reads the whole time since, and
    no change of the wall clock moves it. Linux only, as this config is."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


PROCESS_AGENTS: Final = AgentTable()
"""This kitty's Agent table: the watcher feeds it, the row step and the Agent picker read it."""

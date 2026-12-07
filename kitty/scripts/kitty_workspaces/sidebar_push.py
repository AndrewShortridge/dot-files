"""Sidebar push: the row step, which sends this kitty's Sidebar its Workspace rows once per burst of changes.

Every kitty with the Workspace watcher runs it, the Main kitty included,
on a burst timer of its own: kitty's tab-bar changes arm it, and once
ROW_QUIET_S passes without a change (or ROW_MAX_WAIT_S after the first, so
a steady stream of changes cannot hold it back) the row step reads the tabs
of the OS window the Sidebar is docked in, and only those (through the
kitty object reader, or its `ls` fallback). It makes their Workspace rows
(name, index, active flag, tab count) and pushes them as one row message
(row_codec) on the kitty's nudge channel. The Sidebar then redraws without
asking kitty. Without a Sidebar it reads one attribute per OS window and
sends nothing.

The timer is the one the Sidebar's own debouncer had when it read kitty
itself, so a change shows as fast as then; the snapshot pass keeps its
slower timer (change_tracker) and pushes nothing.
"""

from __future__ import annotations

import time
import traceback
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from kitty_workspaces.change_tracker import ArmTimer
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.domain import OSWindowSnapshot, TabSnapshot, WorkspaceRow, workspace_rows
from kitty_workspaces.kitty_objects import KittyObjectReader, main_loop_timer
from kitty_workspaces.kitty_read import TabRead
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.nudge import send_rows
from kitty_workspaces.row_codec import encode_rows
from kitty_workspaces.transports import BossTransport, RemoteControlBoss

ROW_QUIET_S: Final = 0.03
"""A burst of tab-bar changes is over once this long passes without one."""
ROW_MAX_WAIT_S: Final = 0.1
"""At the latest, the rows are pushed this long after a burst's first change."""


def os_window_rows(tabs: Sequence[TabRead]) -> tuple[WorkspaceRow, ...]:
    """The Workspace rows of an OS window with `tabs`, as the Sidebar's own read of kitty makes them."""
    active = next((tab.workspace for tab in tabs if tab.is_active), None)
    snapshot = OSWindowSnapshot(tabs=tuple(TabSnapshot(tab.workspace) for tab in tabs), active_workspace=active)
    return workspace_rows(snapshot)


@dataclass(frozen=True, slots=True)
class SidebarRows:
    """The row step of kitty `kitty_pid`: pushes its Sidebar the rows of the Sidebar's OS window."""

    uid: int
    kitty_pid: int

    def push(self, sidebar_tabs: Sequence[TabRead] | None) -> None:
        """Push the rows of an OS window with `sidebar_tabs`; nothing when kitty has no Sidebar (None).

        Never raises into the pass: a failed send is printed on kitty's stderr.
        """
        if sidebar_tabs is None:
            return
        try:
            send_rows(self.uid, self.kitty_pid, encode_rows(os_window_rows(sidebar_tabs)))
        except OSError:
            traceback.print_exc()


class SidebarReader(Protocol):
    def sidebar_tabs(self) -> tuple[TabRead, ...] | None:
        """The tabs of the Sidebar's OS window; None when kitty has no Sidebar."""
        ...


class RowBurst:
    """Merges a burst of changes into one call of `fire`: `quiet_s` after the last change, `max_wait_s` after the first.

    kitty's main-loop timers are one-shot, so the first change arms one, and
    a timer that fires before the burst is over arms the next for the rest.
    """

    def __init__(
        self,
        arm_timer: ArmTimer,
        fire: Callable[[], None],
        clock: Callable[[], float],
        quiet_s: float = ROW_QUIET_S,
        max_wait_s: float = ROW_MAX_WAIT_S,
    ) -> None:
        self._arm_timer = arm_timer
        self._fire = fire
        self._clock = clock
        self._quiet_s = quiet_s
        self._max_wait_s = max_wait_s
        self._pending = False
        self._last = 0.0

    def changed(self) -> None:
        now = self._clock()
        self._last = now
        if not self._pending:
            self._pending = True
            self._arm_timer(self._quiet_s, lambda: self._timer_fired(now))

    def _timer_fired(self, first: float) -> None:
        due = min(self._last + self._quiet_s, first + self._max_wait_s)
        now = self._clock()
        if now < due:
            self._arm_timer(due - now, lambda: self._timer_fired(first))
            return
        self._pending = False
        self._fire()


class RowPasses:
    """The row step of this kitty, once per burst of tab-bar changes (`burst.changed()`)."""

    def __init__(
        self,
        reader: SidebarReader,
        fallback: Callable[[], SidebarReader],
        rows: SidebarRows,
        arm_timer: ArmTimer,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.burst = RowBurst(arm_timer, self._pass_reporting, clock)
        self._reader = reader
        self._fallback = fallback
        self._rows = rows

    def run_pass(self) -> None:
        """One row step; through `ls` from now on when the kitty object reader reports kitty changed."""
        try:
            tabs = self._reader.sidebar_tabs()
        except KittyInternalsChanged:
            self._reader = self._fallback()
            tabs = self._reader.sidebar_tabs()
        self._rows.push(tabs)

    def _pass_reporting(self) -> None:
        # Runs from kitty's main-loop timer, which may not see an exception.
        try:
            self.run_pass()
        except Exception:
            traceback.print_exc()


def start_rows(boss: RemoteControlBoss, rows: SidebarRows) -> RowPasses:
    """The row passes of this kitty."""
    transport = BossTransport(boss)
    return RowPasses(KittyObjectReader(boss), lambda: LsReader(transport), rows, main_loop_timer())

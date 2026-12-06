"""Toggle use case: show a closed Drawer, close a shown one.

Hide closes the Drawer (its kitty exits) instead of unmapping the panel:
COSMIC keeps keyboard focus on an unmapped layer surface and never
reconfigures a re-shown one, which traps the keyboard. A destroyed surface
hands focus back to the previous window. What runs in the Drawer survives in
the Drawer backend and comes back on the next show.

Each toggle holds the group's lock until the Drawer has opened (show) or gone
(hide). A second press in that time is reported as BUSY and dropped instead
of starting the Drawer again, which on a half-started Drawer would toggle its
visibility. Two narrow windows remain: a Drawer that takes longer than the
show bound to open, and a show that lands while an exiting Drawer is still
shutting down.
"""

from __future__ import annotations

import enum
import time
from collections.abc import Callable
from dataclasses import dataclass

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.ports import DrawerBackend, DrawerWindow, ToggleLock

_POLL_INTERVAL_S = 0.02


class Outcome(enum.Enum):
    SHOWN = "shown"
    HIDDEN = "hidden"
    BUSY = "busy"
    SHOW_TIMED_OUT = "show timed out"
    HIDE_TIMED_OUT = "hide timed out"


@dataclass(frozen=True, slots=True)
class DrawerToggle:
    backend: DrawerBackend
    window: DrawerWindow
    lock: ToggleLock
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    show_timeout_s: float = 3.0
    hide_timeout_s: float = 2.0

    def toggle(self, group: DrawerGroup, cwd: str) -> Outcome:
        with self.lock.try_acquire(group) as acquired:
            if not acquired:
                return Outcome.BUSY
            if self.window.is_open(group):
                return self._hide(group)
            return self._show(group, cwd)

    def _hide(self, group: DrawerGroup) -> Outcome:
        self.window.close(group)
        gone = self._wait_until(lambda: not self.window.is_open(group), self.hide_timeout_s)
        return Outcome.HIDDEN if gone else Outcome.HIDE_TIMED_OUT

    def _show(self, group: DrawerGroup, cwd: str) -> Outcome:
        self.window.open(group, self.backend.attach_argv(group, cwd))
        up = self._wait_until(lambda: self.window.is_open(group), self.show_timeout_s)
        return Outcome.SHOWN if up else Outcome.SHOW_TIMED_OUT

    def _wait_until(self, condition: Callable[[], bool], timeout_s: float) -> bool:
        deadline = self.clock() + timeout_s
        while not condition():
            if self.clock() >= deadline:
                return False
            self.sleep(_POLL_INTERVAL_S)
        return True

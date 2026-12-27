"""The wait before the Which-key popup shows: a state machine that takes its keys and its timer from the caller, so it
is tested with a fake timer and no real time.

One wait per chord. The press starts it; when WAIT_S pass with the chord pending and no key heard, the timer expires
and the wait asks for the popup, once. Each key the chord stays pending on starts the wait again from that key, until
the wait has ended: once it asked for the popup (shown, or refused as the popup may not open now) no later key starts
it again. The chord ending, however it ends, cancels it: an expiry kitty had already queued then asks for nothing,
nor does the expiry of a timer a key replaced.

kitty's timer is `kitty.fast_data_types.add_timer` / `remove_timer` (child-monitor.c at kitty 0.51.1): a one-shot
timer on kitty's main loop, its callback called with its id on the main thread. Starting the wait is that one C
call, a few microseconds on the press's path; no process starts before the wait ends. Python has no call that re-arms
a timer (kitty's update_main_loop_timer, glfw.c, is C only), so a key starts the wait again with remove_timer then
add_timer: about 1.7 µs per pending key on kitty's main thread, measured in a private kitty 0.51.1.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Protocol

WAIT_S: Final = 0.1
"""How long a pause shows the popup: 100 ms with no key."""


class Timer(Protocol):
    """kitty's main-loop timers (kitty.fast_data_types), as the wait uses them."""

    def add_timer(self, callback: Callable[[int | None], None], interval: float, repeats: bool, /) -> int:
        """Call `callback` with the timer's id once `interval` seconds pass (again every `interval` while
        `repeats`); the timer's id, 0 when kitty has no timer left."""
        ...

    def remove_timer(self, timer_id: int, /) -> None:
        """Stop the timer `timer_id`, so its callback is not called."""
        ...


class PopupWait:
    """One chord's wait before the Which-key popup: calls `show` with itself when WAIT_S pass after `start` or the
    last `key` with no `cancel`, at most once."""

    __slots__ = ("_show", "_timer", "_timer_id")

    def __init__(self, timer: Timer, show: Callable[[PopupWait], None]) -> None:
        self._timer = timer
        self._show = show
        self._timer_id: int | None = None
        """The running timer's id; None while no wait is running."""

    def start(self) -> None:
        """Start waiting. A kitty with no timer left (add_timer's 0) leaves the wait not running: no popup."""
        self._timer_id = self._timer.add_timer(self._expired, WAIT_S, False) or None

    def key(self) -> None:
        """A key the chord stays pending on was heard: while the wait runs it starts again from now; once the wait has
        ended (the popup asked for, the chord ended, or kitty had no timer left) it does nothing."""
        if self._timer_id is None:
            return
        self._timer.remove_timer(self._timer_id)
        self.start()

    def cancel(self) -> None:
        """The chord ended: stop waiting; again, or once the wait is over, it does nothing."""
        timer_id, self._timer_id = self._timer_id, None
        if timer_id is not None:
            self._timer.remove_timer(timer_id)

    def _expired(self, timer_id: int | None) -> None:
        if self._timer_id is None or timer_id != self._timer_id:  # cancelled or replaced after kitty queued the call
            return
        self._timer_id = None
        self._show(self)

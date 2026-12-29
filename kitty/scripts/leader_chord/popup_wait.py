"""The wait before the Which-key popup shows: a state machine that takes its keys and its timer from the caller, so it
is tested with a fake timer and no real time.

One wait per chord. The press starts it; WAIT_S is 0, so kitty's one-shot timer falls due on its main loop's next turn
after the press, and with the chord still pending the wait asks for the popup then, once (ADR-0009). That turn runs
its due timers before its own key events (glfw/backend_utils.c pollForEvents, then glfw/wl_window.c:1461-1464 at
kitty 0.51.1), so a key typed after the press normally finds the popup open. Not always: Wayland events already
queued are dispatched before that turn's timers (glfw/wl_window.c:1440-1441), and such a key acts as one from the
press's own turn. Keys kitty dispatches in the press's own turn (a macro, keys read together) come first: one that
ends the chord cancels the wait, so that chord opens nothing; each one the chord stays pending on starts the wait
again from that key, so the popup opens on the turn after the last of them, at the level they reached. Once the wait
has ended, having asked for the popup (shown, or refused as the popup may not open now), no later key starts it
again. The chord ending, however it ends, cancels it: an expiry kitty had already queued then asks for nothing, nor
does the expiry of a timer a key replaced.

kitty's timer is `kitty.fast_data_types.add_timer` / `remove_timer` (child-monitor.c at kitty 0.51.1): a one-shot
timer on kitty's main loop, its callback called with its id on the main thread. Starting the wait is that one C
call, a few microseconds on the press's path; no process starts in the press's own turn. Python has no call that
re-arms a timer (kitty's update_main_loop_timer, glfw.c, is C only), so a key starts the wait again with remove_timer
then add_timer: about 1.7 µs per pending key on kitty's main thread, measured in a private kitty 0.51.1.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Protocol

WAIT_S: Final = 0
"""The wait's interval: 0, so kitty's one-shot timer fires on its main loop's next turn and the popup is asked for on
the turn after the press (or after the last pending key kitty dispatched in that turn)."""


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
    """One chord's wait before the Which-key popup: calls `show` with itself on kitty's main-loop turn after `start`
    or the last `key` (WAIT_S after it) with no `cancel`, at most once."""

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

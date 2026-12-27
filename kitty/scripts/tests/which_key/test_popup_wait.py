"""The wait before the Which-key popup shows, as a state machine against a fake timer and no real time: a key before
the expiry never yields a show and starts the wait again, an expiry with the chord pending yields exactly one show,
and an expiry after the chord ended, or of a timer a key replaced, yields nothing."""

from __future__ import annotations

import unittest
from collections.abc import Callable
from dataclasses import dataclass

from leader_chord.popup_wait import WAIT_S, PopupWait
from leader_chord_fakes import FakeTimers


@dataclass
class _NoTimerLeft:
    """kitty with no timer left: add_timer answers 0, and nothing is ever called."""

    added: int = 0

    def add_timer(self, _callback: Callable[[int | None], None], _interval: float, _repeats: bool, /) -> int:
        self.added += 1
        return 0

    def remove_timer(self, timer_id: int, /) -> None:
        raise AssertionError(f"removed timer {timer_id}, which kitty never gave")


class PopupWaitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.timers = FakeTimers()
        self.shows: list[PopupWait] = []
        self.wait = PopupWait(self.timers, self.shows.append)

    def queued(self) -> dict[int, Callable[[int | None], None]]:
        """The running timers' callbacks by id, as kitty would have queued them."""
        return {timer_id: callback for timer_id, (callback, _interval) in self.timers.running.items()}

    def test_a_key_before_expiry_never_shows_and_starts_the_wait_again(self) -> None:
        self.wait.start()
        first = self.queued()

        for _ in range(4):
            self.wait.key()

        self.assertEqual(self.shows, [])
        self.assertEqual(self.timers.started, [WAIT_S] * 5)
        self.assertEqual(self.timers.removed, [1, 2, 3, 4])
        self.assertEqual(list(self.timers.running), [5])
        for timer_id, callback in first.items():
            callback(timer_id)  # the replaced timer's call, had kitty queued it
        self.assertEqual(self.shows, [])
        self.timers.expire()
        self.assertEqual(self.shows, [self.wait], "the wait the last key started still shows")

    def test_an_expiry_with_the_chord_pending_shows_exactly_once(self) -> None:
        self.wait.start()
        self.wait.key()

        self.timers.expire()
        self.timers.expire()

        self.assertEqual(self.shows, [self.wait])

    def test_once_shown_a_key_starts_no_wait_and_shows_nothing_more(self) -> None:
        self.wait.start()
        self.timers.expire()

        self.wait.key()
        self.timers.expire()

        self.assertEqual(self.timers.started, [WAIT_S])
        self.assertEqual(self.shows, [self.wait])

    def test_an_expiry_after_the_chord_ended_shows_nothing(self) -> None:
        self.wait.start()
        queued = self.queued()
        self.wait.key()
        queued |= self.queued()

        self.wait.cancel()
        for timer_id, callback in queued.items():
            callback(timer_id)  # kitty had already queued the call
        self.wait.key()

        self.assertEqual(self.shows, [])
        self.assertEqual(self.timers.running, {})
        self.assertEqual(len(self.timers.started), 2, "a key after the chord ended starts no wait")

    def test_a_kitty_with_no_timer_left_never_shows(self) -> None:
        timers = _NoTimerLeft()
        wait = PopupWait(timers, self.shows.append)

        wait.start()
        wait.key()
        wait.cancel()

        self.assertEqual((timers.added, self.shows), (1, []))


if __name__ == "__main__":
    unittest.main()

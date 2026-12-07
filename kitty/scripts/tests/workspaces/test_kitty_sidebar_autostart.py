"""Sidebar autostart: kitty's first OS window gets the Sidebar once, on the tick after on_load; Drawers never do,
nor does a kitty whose start-up restore places the Sidebar."""

from __future__ import annotations

import unittest
from collections.abc import Callable
from dataclasses import dataclass, field

from kitty_sidebar_autostart import schedule_sidebar


@dataclass
class FakeTimers:
    """kitty's main-loop timers: (callback, interval, repeats), fired by the test."""

    timers: list[tuple[Callable[[int | None], None], float, bool]] = field(default_factory=list)

    def add_timer(self, callback: Callable[[int | None], None], interval: float, repeats: bool) -> int:
        self.timers.append((callback, interval, repeats))
        return len(self.timers)

    def tick(self) -> None:
        """Run the main loop's next tick: every due timer fires, one-shot timers are then gone."""
        due = self.timers
        self.timers = [timer for timer in due if timer[2]]
        for timer_id, (callback, _, _) in enumerate(due, start=1):
            callback(timer_id)


@dataclass
class Sidebar:
    shown: int = 0

    def show(self) -> None:
        self.shown += 1


class ScheduleSidebarTest(unittest.TestCase):
    def setUp(self) -> None:
        self.timers = FakeTimers()
        self.sidebar = Sidebar()

    def test_shows_the_sidebar_once_on_the_next_tick(self) -> None:
        schedule_sidebar(
            self.sidebar.show, is_drawer=False, add_timer=self.timers.add_timer, restore_places_sidebar=lambda: False
        )
        self.assertEqual(self.sidebar.shown, 0, "no OS window exists yet during on_load")

        for _ in range(3):
            self.timers.tick()

        self.assertEqual(self.sidebar.shown, 1)

    def test_a_drawer_never_gets_a_sidebar(self) -> None:
        schedule_sidebar(
            self.sidebar.show, is_drawer=True, add_timer=self.timers.add_timer, restore_places_sidebar=lambda: False
        )

        self.timers.tick()

        self.assertEqual(self.sidebar.shown, 0)

    def test_a_restore_that_places_the_sidebar_replaces_the_first_os_window_rule(self) -> None:
        places: list[bool] = [False]
        schedule_sidebar(
            self.sidebar.show,
            is_drawer=False,
            add_timer=self.timers.add_timer,
            restore_places_sidebar=lambda: places[0],
        )
        # The refresh watcher's on_load, after this one, finds a snapshot index it can read.
        places[0] = True

        self.timers.tick()

        self.assertEqual(self.sidebar.shown, 0)


if __name__ == "__main__":
    unittest.main()

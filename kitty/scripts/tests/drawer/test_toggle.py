"""The Drawer toggle use case against fakes of the Drawer window, the toggle lock and the Drawer backend."""

from __future__ import annotations

import unittest
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.toggle import DrawerToggle, Outcome

GROUP = DrawerGroup("ws")
NEVER = 10**9


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeDrawerWindow:
    """The group's Drawer: after an open or close it changes state some polls later."""

    def __init__(self, polls_until_open: int) -> None:
        self.state_open = False
        self.flip_after_polls: int | None = None
        self.polls_until_open = polls_until_open
        self.opened: list[tuple[DrawerGroup, list[str]]] = []
        self.closed: list[DrawerGroup] = []
        self.on_poll: Callable[[], None] = lambda: None

    def is_open(self, group: DrawerGroup) -> bool:
        assert group == GROUP, group
        self.on_poll()
        if self.flip_after_polls is not None:
            if self.flip_after_polls == 0:
                self.state_open = not self.state_open
                self.flip_after_polls = None
            else:
                self.flip_after_polls -= 1
        return self.state_open

    def open(self, group: DrawerGroup, argv: Sequence[str]) -> None:
        self.opened.append((group, list(argv)))
        self.flip_after_polls = self.polls_until_open

    def close(self, group: DrawerGroup) -> None:
        self.closed.append(group)


class FakeToggleLock:
    def __init__(self) -> None:
        self.held: set[DrawerGroup] = set()

    @contextmanager
    def try_acquire(self, group: DrawerGroup) -> Generator[bool, None, None]:
        if group in self.held:
            yield False
            return
        self.held.add(group)
        try:
            yield True
        finally:
            self.held.discard(group)


class FakeBackend:
    def attach_argv(self, group: DrawerGroup, cwd: str) -> list[str]:
        return ["attach", group.name, cwd]


class DrawerToggleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.window = FakeDrawerWindow(polls_until_open=3)
        self.lock = FakeToggleLock()
        self.drawer_toggle = DrawerToggle(
            backend=FakeBackend(),
            window=self.window,
            lock=self.lock,
            clock=self.clock.monotonic,
            sleep=self.clock.sleep,
        )

    def test_a_closed_drawer_is_opened_running_the_backend_attach_command(self) -> None:
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.SHOWN)
        self.assertEqual(self.window.opened, [(GROUP, ["attach", "ws", "/work"])])
        self.assertTrue(self.window.state_open)
        self.assertEqual(self.window.closed, [])

    def test_a_shown_drawer_is_closed_and_the_toggle_waits_until_it_is_gone(self) -> None:
        self.window.state_open = True
        self.window.flip_after_polls = 4
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.HIDDEN)
        self.assertEqual(self.window.closed, [GROUP])
        self.assertFalse(self.window.state_open)
        self.assertEqual(self.window.opened, [])

    def test_show_then_hide_then_show_again(self) -> None:
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/a"), Outcome.SHOWN)
        self.window.flip_after_polls = 1  # kitty exits shortly after its windows close
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/a"), Outcome.HIDDEN)
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/b"), Outcome.SHOWN)
        self.assertEqual([argv[-1] for _, argv in self.window.opened], ["/a", "/b"])

    def test_a_press_while_another_toggle_holds_the_group_lock_does_nothing(self) -> None:
        self.lock.held.add(GROUP)
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.BUSY)
        self.assertEqual(self.window.opened, [])
        self.assertEqual(self.window.closed, [])

    def test_a_second_press_during_startup_is_busy_instead_of_toggling_the_half_started_drawer(
        self,
    ) -> None:
        second: list[Outcome] = []

        def press_again() -> None:
            if self.window.opened and not second:
                second.append(self.drawer_toggle.toggle(GROUP, "/work"))

        self.window.on_poll = press_again
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.SHOWN)
        self.assertEqual(second, [Outcome.BUSY])
        self.assertEqual(len(self.window.opened), 1)

    def test_other_groups_are_not_blocked_by_a_busy_group(self) -> None:
        self.lock.held.add(DrawerGroup("other"))
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.SHOWN)

    def test_a_drawer_that_never_opens_times_out_after_the_show_bound(self) -> None:
        self.window.polls_until_open = NEVER
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.SHOW_TIMED_OUT)
        self.assertGreaterEqual(self.clock.now, self.drawer_toggle.show_timeout_s)
        self.assertLess(self.clock.now, self.drawer_toggle.show_timeout_s + 0.1)

    def test_a_drawer_that_never_closes_times_out_after_the_hide_bound(self) -> None:
        self.window.state_open = True
        self.assertIs(self.drawer_toggle.toggle(GROUP, "/work"), Outcome.HIDE_TIMED_OUT)
        self.assertGreaterEqual(self.clock.now, self.drawer_toggle.hide_timeout_s)
        self.assertLess(self.clock.now, self.drawer_toggle.hide_timeout_s + 0.1)


if __name__ == "__main__":
    unittest.main()

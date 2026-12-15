"""Change tracker: one pass per burst of watcher events, a pass at once on quit, and which Workspaces each pass rebuilds or discards."""

from __future__ import annotations

import unittest

from kitty_workspaces.change_tracker import BURST_S, ChangeTracker, PassPlan
from kitty_workspaces.kitty_read import KittyRead, TabRead
from kitty_workspaces.snapshot_fakes import FakeMainLoop
from kitty_workspaces.snapshot_writer import TabCapture


def no_capture(_reported_cwds: object) -> TabCapture:
    raise AssertionError("the tracker never captures")


def tab(
    tab_id: int, workspace: str | None, *window_ids: int, title: str | None = None, active: bool = False
) -> TabRead:
    return TabRead(
        tab_id=tab_id,
        workspace=workspace,
        title=title,
        layout="tall",
        groups=tuple((window_id,) for window_id in window_ids),
        active_group=0,
        is_active=active,
        capture=no_capture,
    )


def kitty(*tabs: TabRead) -> KittyRead:
    return KittyRead(os_windows=(tabs,), active_os_window=0)


ALPHA_TAB = tab(1, "alpha", 1, 2)
BETA_TAB = tab(2, "beta", 3)


class BurstTest(unittest.TestCase):
    def setUp(self) -> None:
        self.loop = FakeMainLoop()
        self.passes: list[float] = []
        self.tracker = ChangeTracker(self.loop.arm, lambda: self.passes.append(self.loop.clock.now))

    def test_a_burst_of_events_runs_one_pass_a_burst_after_its_first_event(self) -> None:
        self.tracker.tab_bar_changed()
        self.loop.advance(0.05)
        self.tracker.cwd_reported(1, "/tmp")
        self.tracker.command_started(1, "make")
        self.loop.advance(0.05)
        self.tracker.command_stopped(1)
        self.tracker.tab_bar_changed()

        self.loop.advance(BURST_S)

        self.assertEqual(self.passes, [BURST_S])

    def test_an_event_after_a_pass_starts_the_next_burst(self) -> None:
        self.tracker.tab_bar_changed()
        self.loop.advance(BURST_S)
        self.tracker.tab_bar_changed()
        self.loop.advance(BURST_S / 2)
        self.assertEqual(len(self.passes), 1)

        self.loop.advance(BURST_S / 2)

        self.assertEqual(len(self.passes), 2)

    def test_no_event_runs_no_pass(self) -> None:
        self.loop.advance(10 * BURST_S)

        self.assertEqual(self.passes, [])

    def test_a_confirmed_quit_runs_a_pass_at_once_and_none_after_it(self) -> None:
        self.tracker.tab_bar_changed()

        self.tracker.quit_confirmed()
        self.assertEqual(self.passes, [0.0])
        for event in (self.tracker.tab_bar_changed, lambda: self.tracker.cwd_reported(1, "/")):
            event()
        self.tracker.quit_confirmed()
        self.loop.advance(10 * BURST_S)

        self.assertEqual(self.passes, [0.0])


class PlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.loop = FakeMainLoop()
        self.tracker = ChangeTracker(self.loop.arm, lambda: None)

    def settle(self, read: KittyRead) -> PassPlan:
        plan = self.tracker.plan(read)
        self.tracker.settled(plan)
        return plan

    def test_the_first_pass_rebuilds_every_open_workspace_in_workspace_order(self) -> None:
        plan = self.settle(kitty(tab(9, None, 9), BETA_TAB, ALPHA_TAB, tab(4, "beta", 4)))

        self.assertEqual(plan.changed, ("beta", "alpha"))
        self.assertEqual(plan.discarded, frozenset())

    def test_an_unchanged_kitty_rebuilds_nothing(self) -> None:
        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        self.assertEqual(self.settle(kitty(ALPHA_TAB, BETA_TAB)).changed, ())

    def test_a_changed_tab_rebuilds_only_its_workspace(self) -> None:
        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        for changed in (tab(1, "alpha", 1, 2, title="mine"), tab(1, "alpha", 1), tab(1, "alpha", 1, 2, active=True)):
            with self.subTest(tab=changed):
                self.assertEqual(self.tracker.plan(kitty(changed, BETA_TAB)).changed, ("alpha",))

    def test_a_window_that_reported_rebuilds_its_workspace_until_a_pass_settles(self) -> None:
        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        self.tracker.cwd_reported(3, "/srv")
        self.assertEqual(self.settle(kitty(ALPHA_TAB, BETA_TAB)).changed, ("beta",))

        self.assertEqual(self.settle(kitty(ALPHA_TAB, BETA_TAB)).changed, ())

    def test_reported_directories_and_commands_are_kept_per_window_while_it_exists(self) -> None:
        self.tracker.cwd_reported(1, "/a")
        self.tracker.cwd_reported(1, "/b")
        self.tracker.cwd_reported(7, "/gone")
        self.tracker.command_started(2, "nvim notes.md")
        self.tracker.command_started(3, "make")
        self.tracker.command_stopped(3)

        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        self.assertEqual(dict(self.tracker.reported_cwds), {1: "/b"})
        self.assertEqual(dict(self.tracker.commands), {2: "nvim notes.md"})

    def test_a_workspace_gone_while_kitty_keeps_running_is_discarded(self) -> None:
        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        plan = self.settle(kitty(BETA_TAB))

        self.assertEqual(plan.discarded, frozenset({"alpha"}))
        self.assertEqual(self.settle(kitty(BETA_TAB)).discarded, frozenset())

    def test_workspaces_gone_with_kittys_last_tab_are_kept(self) -> None:
        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        self.assertEqual(self.settle(KittyRead(os_windows=((),), active_os_window=-1)).discarded, frozenset())

    def test_after_a_failed_pass_every_workspace_is_rebuilt(self) -> None:
        self.settle(kitty(ALPHA_TAB, BETA_TAB))

        self.tracker.failed()

        self.assertEqual(self.tracker.plan(kitty(ALPHA_TAB, BETA_TAB)).changed, ("alpha", "beta"))


if __name__ == "__main__":
    unittest.main()

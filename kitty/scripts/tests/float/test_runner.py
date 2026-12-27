"""The float's run path over the float host's fake kitty: what RunAfterClose runs against the Target window once the
float has closed, combine_against and require_combine, as the Pickers' launcher and the Leader chord's launcher use
them."""

from __future__ import annotations

import unittest
from functools import partial

from float_fakes import PANE_ID, ActionRunningBoss, Kitty
from kitty_float.host import GAVE_WAY_MARK, KittyInternalsMissing, KittyWindow
from kitty_float.runner import RunAfterClose, combine_against, require_combine

TITLE = "float failed"
WORKSPACES = ("picker", "workspaces")
"""The kind of float the Workspace picker is, as the fake kitty opens it."""
GO_TO_WORKSPACE = "kitten picker_kitten.py workspaces"
"""The action of the Workspace picker's Leader chord, which opens it over the window it runs against."""


class Runner:
    """A kitty with the pane as the Target window and a float over it, whose RunAfterClose hears its close."""

    def __init__(self) -> None:
        self.kitty = Kitty()
        self.boss = ActionRunningBoss(self.kitty.boss.window_id_map)
        self.kitty.boss = self.boss
        self.overlay = self.kitty.open_overlay()
        self.after = RunAfterClose(self.boss, PANE_ID, TITLE, self.kitty.ticks.later)
        self.overlay.actions_on_close.append(self.after.on_close)

    def run(self, action: str, *, replaced: str | None = None) -> None:
        """Ask to run `action` against the Target window as a launcher runs a picked row, then close the overlay as
        kitty does once it is marked for close, then kitty's later ticks."""
        act = partial(combine_against, self.boss, action, show=self.after.show, replaced=replaced)
        self.after.run(self.overlay, f"`{action}`", act)
        self.kitty.close(self.overlay)
        self.kitty.tick()


class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = Runner()

    def test_a_run_closes_the_overlay_then_runs_the_action_against_the_target_window(self) -> None:
        show = self.runner.after.show
        act = partial(combine_against, self.runner.boss, "neighboring_window left", show=show, replaced=None)
        self.runner.after.run(self.runner.overlay, "`neighboring_window left`", act)
        self.assertEqual(self.runner.boss.closing, [self.runner.overlay])
        self.runner.kitty.close(self.runner.overlay)
        self.assertEqual(self.runner.boss.ran, [])  # not while kitty closes the overlay
        self.runner.kitty.tick()
        self.assertEqual(self.runner.boss.ran, [("neighboring_window left", self.runner.kitty.pane)])
        self.assertEqual(self.runner.boss.errors, [])

    def test_only_the_first_request_counts(self) -> None:
        self.runner.after.fail(self.runner.overlay, "the binary exited")
        self.runner.run("close_window")
        self.assertEqual(self.runner.boss.ran, [])
        self.assertEqual(self.runner.boss.errors, [(TITLE, "the binary exited")])

    def test_closing_with_no_request_runs_nothing(self) -> None:
        self.runner.kitty.close(self.runner.overlay)
        self.runner.kitty.tick()
        self.assertEqual((self.runner.boss.ran, self.runner.boss.errors), ([], []))


class FailureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = Runner()

    def test_a_vanished_target_window_shows_an_error_and_runs_nothing(self) -> None:
        act = partial(combine_against, self.runner.boss, "close_window", show=self.runner.after.show, replaced=None)
        self.runner.after.run(self.runner.overlay, "`close_window`", act)
        self.runner.kitty.close(self.runner.overlay)
        del self.runner.boss.window_id_map[PANE_ID]
        self.runner.kitty.tick()
        self.assertEqual(
            self.runner.boss.errors,
            [(TITLE, f"The Target window (id {PANE_ID}) closed before `close_window` could run.")],
        )
        self.assertEqual(self.runner.boss.ran, [])

    def test_an_action_kitty_runs_nothing_for_shows_an_error(self) -> None:
        self.runner.boss.consumed = False
        self.runner.run("bogus_action")
        ((title, message),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("kitty ran nothing for `bogus_action`", message)

    def test_an_action_that_raises_shows_its_traceback(self) -> None:
        self.runner.boss.failure = RuntimeError("broken on purpose")
        self.runner.run("close_window")
        ((title, report),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("Traceback", report)
        self.assertIn("broken on purpose", report)

    def test_an_act_left_for_soon_that_raises_shows_its_traceback_and_leaves_the_overlay_open(self) -> None:
        def broken() -> None:
            raise RuntimeError("broken on purpose")

        self.runner.after.soon(broken)
        self.assertEqual(self.runner.boss.errors, [], "not until a later tick")
        self.runner.kitty.tick()
        ((title, report),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("broken on purpose", report)
        self.assertEqual(self.runner.boss.closing, [])

    def test_a_failure_heard_once_kitty_ran_the_overlays_close_actions_shows_once_on_a_later_tick_closing_nothing(
        self,
    ) -> None:
        # Heard from the overlay's close watchers, which kitty calls after its close actions: kitty already removed it.
        self.runner.kitty.close(self.runner.overlay)

        self.runner.after.fail(self.runner.overlay, "the binary exited")
        self.runner.after.fail(self.runner.overlay, "a second failure")

        self.assertEqual((self.runner.boss.errors, self.runner.boss.closing), ([], []))
        self.runner.kitty.tick()
        self.assertEqual(self.runner.boss.errors, [(TITLE, "the binary exited")])
        self.assertEqual((self.runner.boss.closing, self.runner.kitty.ticks.pending), ([], []))

    def test_a_boss_that_cannot_run_actions_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.combine`, which the launcher"):
            require_combine(Kitty().boss, "the launcher")


class PressedAgainTest(unittest.TestCase):
    """A float that took the Workspace picker's place over the Target window: an action it runs that opens a float of
    that kind over the Target window opens nothing, so the Workspace picker's key toggles it."""

    def setUp(self) -> None:
        self.runner = Runner()
        self.runner.boss.kittens[GO_TO_WORKSPACE] = self.open_workspaces

    def open_workspaces(self, window: KittyWindow) -> None:
        self.runner.kitty.open(WORKSPACES, window.id)

    def open_palette(self, window: KittyWindow) -> None:
        self.runner.kitty.open(("picker", "commands"), window.id)

    def test_the_replaced_floats_action_runs_and_opens_nothing(self) -> None:
        launched = len(self.runner.kitty.launched)
        self.runner.run(GO_TO_WORKSPACE, replaced=" ".join(WORKSPACES))
        self.assertEqual(len(self.runner.kitty.launched), launched, "no Workspace picker again")
        self.assertEqual(self.runner.boss.ran, [(GO_TO_WORKSPACE, self.runner.kitty.pane)])
        self.assertNotIn(GAVE_WAY_MARK, vars(self.runner.kitty.pane))
        self.assertEqual(self.runner.boss.errors, [])

    def test_another_kinds_action_opens_that_float(self) -> None:
        self.runner.boss.kittens["kitten picker_kitten.py commands"] = self.open_palette
        self.runner.run("kitten picker_kitten.py commands", replaced=" ".join(WORKSPACES))
        self.assertEqual(self.runner.kitty.launched[-1][-2:], ["picker", "commands"])
        self.assertNotIn(GAVE_WAY_MARK, vars(self.runner.kitty.pane))

    def test_with_nothing_replaced_the_action_opens_its_float(self) -> None:
        self.runner.run(GO_TO_WORKSPACE)
        self.assertEqual(self.runner.kitty.launched[-1][-2:], list(WORKSPACES))

    def test_the_mark_comes_off_when_the_action_raises(self) -> None:
        self.runner.boss.failure = RuntimeError("broken on purpose")
        self.runner.run(GO_TO_WORKSPACE, replaced=" ".join(WORKSPACES))
        self.assertNotIn(GAVE_WAY_MARK, vars(self.runner.kitty.pane))
        ((title, report),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("broken on purpose", report)


class GoneTest(unittest.TestCase):
    """RunAfterClose.run's `gone`: what its caller does in place of the act when the Target window closed first."""

    def setUp(self) -> None:
        self.runner = Runner()
        self.after = self.runner.after
        self.overlay = self.runner.overlay
        self.acted: list[KittyWindow] = []
        self.gone: list[None] = []

    def run_then_close(self) -> None:
        self.after.run(self.overlay, "`close_window`", self.acted.append, gone=lambda: self.gone.append(None))
        self.runner.kitty.close(self.overlay)

    def test_with_the_target_window_closed_first_the_error_shows_then_gone_is_called_once_and_nothing_acts(
        self,
    ) -> None:
        self.run_then_close()
        del self.runner.boss.window_id_map[PANE_ID]
        self.runner.kitty.tick()

        self.assertEqual(
            self.runner.boss.errors,
            [(TITLE, f"The Target window (id {PANE_ID}) closed before `close_window` could run.")],
        )
        self.assertEqual((self.acted, self.gone), ([], [None]))

    def test_with_the_target_window_there_it_acts_and_gone_is_never_called(self) -> None:
        self.run_then_close()
        self.runner.kitty.tick()

        self.assertEqual((self.acted, self.gone, self.runner.boss.errors), ([self.runner.kitty.pane], [], []))

    def test_a_gone_that_raises_shows_its_traceback(self) -> None:
        def broken() -> None:
            raise RuntimeError("broken on purpose")

        self.after.run(self.overlay, "`close_window`", self.acted.append, gone=broken)
        self.runner.kitty.close(self.overlay)
        del self.runner.boss.window_id_map[PANE_ID]
        self.runner.kitty.tick()

        (_closed, (title, report)) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("broken on purpose", report)


if __name__ == "__main__":
    unittest.main()

"""The float's run path over the float host's fake kitty: the run request, running against the Target window, failures."""

from __future__ import annotations

import unittest

from float_fakes import OVERLAY_ID, PANE_ID, ActionRunningBoss, FakeWindow, Kitty, box_at_bottom_right
from kitty_float.host import FLOAT_MARK, GAVE_WAY_MARK, KittyInternalsMissing, KittyWindow
from kitty_float.protocol import BOX_VAR, RUN_VAR
from kitty_float.runner import RunAfterClose, open_running

TITLE = "which-key float failed"
WHICH_KEY = ("kitten", "which_key.py")
WORKSPACES = ("picker", "workspaces")
"""The kind of float the Workspace picker is, as the fake kitty opens it."""
GO_TO_WORKSPACE = "kitten picker_kitten.py workspaces"
"""The action of the Workspace picker's Leader chord, which opens it over the window it runs against."""


class Runner:
    """A kitty with the pane as the Target window, a float that asks for its size opened over it by the run path."""

    def __init__(self) -> None:
        self.kitty = Kitty()
        self.boss = ActionRunningBoss(self.kitty.boss.window_id_map)
        self.kitty.boss = self.boss
        open_running(self.boss, PANE_ID, ["kitten", "which_key.py"], self.kitty.internals, TITLE)

    def overlay(self) -> FakeWindow:
        return self.boss.window_id_map[OVERLAY_ID]


class OpenTest(unittest.TestCase):
    def test_floats_the_program_hidden_until_it_asks_for_a_size(self) -> None:
        runner = Runner()
        overlay = runner.overlay()
        self.assertFalse(overlay.rendered)
        overlay.set_user_var(BOX_VAR, "30x10")
        self.assertTrue(overlay.rendered)
        self.assertEqual(overlay.screen, box_at_bottom_right(30, 10))

    def test_a_tab_already_floating_closes_its_float_and_opens_nothing(self) -> None:
        runner = Runner()
        overlay = runner.overlay()
        open_running(runner.boss, PANE_ID, ["kitten", "which_key.py"], runner.kitty.internals, TITLE)
        self.assertEqual(len(runner.kitty.launched), 1)
        self.assertEqual(runner.boss.closing, [overlay])

    def test_over_a_float_of_another_kind_it_opens_over_that_floats_window_once_it_has_closed(self) -> None:
        kitty = Kitty()
        boss = ActionRunningBoss(kitty.boss.window_id_map)
        kitty.boss = boss
        picker = kitty.open_overlay()  # a Picker, say: another kind
        open_running(boss, OVERLAY_ID, ["kitten", "which_key.py"], kitty.internals, TITLE)  # ctrl+space in it
        self.assertEqual(boss.closing, [picker])
        kitty.close(picker)
        kitty.tick()
        self.assertEqual(kitty.launched[-1][-2:], ["kitten", "which_key.py"])
        self.assertIn(f"--next-to=id:{PANE_ID}", kitty.launched[-1])
        which_key = boss.window_id_map[OVERLAY_ID]
        which_key.set_user_var(RUN_VAR, "kitten picker_kitten.py workspaces")
        kitty.close(which_key)
        kitty.tick()
        self.assertEqual(boss.ran, [("kitten picker_kitten.py workspaces", kitty.pane)])
        self.assertEqual(boss.errors, [])

    def test_a_boss_that_cannot_run_actions_is_named_and_nothing_is_launched(self) -> None:
        kitty = Kitty()
        with self.assertRaisesRegex(
            KittyInternalsMissing, r"^kitty has no `Boss\.combine`, which the float's run path"
        ):
            open_running(kitty.boss, PANE_ID, ["program"], kitty.internals, TITLE)  # pyright: ignore[reportArgumentType] -- the point: no combine
        self.assertEqual(kitty.launched, [])


class RunRequestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = Runner()

    def test_a_run_request_closes_the_overlay_then_runs_the_action_against_the_target_window(self) -> None:
        overlay = self.runner.overlay()
        overlay.set_user_var(RUN_VAR, "neighboring_window left")
        self.assertEqual(self.runner.boss.closing, [overlay])
        self.runner.kitty.close(overlay)
        self.assertEqual(self.runner.boss.ran, [])  # not while kitty closes the overlay
        self.runner.kitty.tick()
        self.assertEqual(self.runner.boss.ran, [("neighboring_window left", self.runner.kitty.pane)])
        self.assertEqual(self.runner.boss.errors, [])

    def test_a_run_request_before_the_box_shows_runs_too(self) -> None:
        self.runner.kitty.pick("close_window")
        self.assertEqual(self.runner.boss.ran, [("close_window", self.runner.kitty.pane)])

    def test_only_the_first_run_request_counts(self) -> None:
        self.runner.overlay().set_user_var(RUN_VAR, "new_tab")
        self.runner.kitty.pick("close_window")
        self.assertEqual(self.runner.boss.ran, [("new_tab", self.runner.kitty.pane)])

    def test_other_user_vars_and_empty_requests_are_not_run_requests(self) -> None:
        overlay = self.runner.overlay()
        overlay.set_user_var("something_else", "close_window")
        overlay.set_user_var(RUN_VAR, "")
        self.assertEqual(self.runner.boss.closing, [])

    def test_closing_with_no_run_request_runs_nothing(self) -> None:
        self.runner.kitty.close(self.runner.overlay())
        self.runner.kitty.tick()
        self.assertEqual((self.runner.boss.ran, self.runner.boss.errors), ([], []))


class FailureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = Runner()

    def test_a_vanished_target_window_shows_an_error_and_runs_nothing(self) -> None:
        overlay = self.runner.overlay()
        overlay.set_user_var(RUN_VAR, "close_window")
        self.runner.kitty.close(overlay)
        del self.runner.boss.window_id_map[PANE_ID]
        self.runner.kitty.tick()
        self.assertEqual(
            self.runner.boss.errors,
            [(TITLE, f"The Target window (id {PANE_ID}) closed before `close_window` could run.")],
        )
        self.assertEqual(self.runner.boss.ran, [])

    def test_an_action_kitty_runs_nothing_for_shows_an_error(self) -> None:
        self.runner.boss.consumed = False
        self.runner.kitty.pick("bogus_action")
        ((title, message),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("kitty ran nothing for `bogus_action`", message)

    def test_an_action_that_raises_shows_its_traceback(self) -> None:
        self.runner.boss.failure = RuntimeError("broken on purpose")
        self.runner.kitty.pick("close_window")
        ((title, report),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("Traceback", report)
        self.assertIn("broken on purpose", report)

    def test_an_act_left_for_soon_that_raises_shows_its_traceback_and_leaves_the_overlay_open(self) -> None:
        after = RunAfterClose(self.runner.boss, PANE_ID, TITLE, self.runner.kitty.ticks.later)

        def broken() -> None:
            raise RuntimeError("broken on purpose")

        after.soon(broken)
        self.assertEqual(self.runner.boss.errors, [], "not until a later tick")
        self.runner.kitty.tick()
        ((title, report),) = self.runner.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("broken on purpose", report)
        self.assertEqual(self.runner.boss.closing, [])


class PressedAgainTest(unittest.TestCase):
    """which-key opened by the Leader in a float (it took that float's place): a chord picked in it that opens a
    float of that kind over the Target window opens nothing, so that float's Leader chord toggles it."""

    def setUp(self) -> None:
        self.kitty = Kitty()
        self.boss = ActionRunningBoss(self.kitty.boss.window_id_map)
        self.kitty.boss = self.boss
        self.boss.kittens[GO_TO_WORKSPACE] = self.open_workspaces
        picker = self.open_workspaces(self.kitty.pane)
        self.open_which_key(OVERLAY_ID)  # ctrl+space in the Workspace picker
        self.kitty.close(picker)
        self.kitty.tick()

    def open_workspaces(self, window: KittyWindow) -> FakeWindow:
        self.kitty.open(WORKSPACES, window.id)
        return self.boss.window_id_map[OVERLAY_ID]

    def open_palette(self, window: KittyWindow) -> None:
        self.kitty.open(("picker", "commands"), window.id)

    def open_which_key(self, over: int) -> None:
        open_running(self.boss, over, WHICH_KEY, self.kitty.internals, TITLE)

    def test_the_replaced_floats_chord_runs_and_opens_nothing(self) -> None:
        self.assertEqual(self.kitty.launched[-1][-2:], list(WHICH_KEY), "which-key took the picker's place")
        self.kitty.pick(GO_TO_WORKSPACE)
        self.assertEqual(len(self.kitty.launched), 2, "no Workspace picker again")
        self.assertEqual(self.boss.ran, [(GO_TO_WORKSPACE, self.kitty.pane)])
        self.assertNotIn(FLOAT_MARK, vars(self.kitty.tab))
        self.assertNotIn(GAVE_WAY_MARK, vars(self.kitty.pane))
        self.assertEqual(self.boss.errors, [])

    def test_another_kinds_chord_opens_that_float(self) -> None:
        self.boss.kittens["kitten picker_kitten.py commands"] = self.open_palette
        self.kitty.pick("kitten picker_kitten.py commands")
        self.assertEqual(self.kitty.launched[-1][-2:], ["picker", "commands"])
        self.assertNotIn(GAVE_WAY_MARK, vars(self.kitty.pane))

    def test_the_chord_pressed_later_from_the_target_window_opens_it_again(self) -> None:
        self.kitty.pick(GO_TO_WORKSPACE)
        self.open_which_key(PANE_ID)  # ctrl+space in the Target window: which-key replaced nothing
        self.kitty.pick(GO_TO_WORKSPACE)
        self.assertEqual(self.kitty.launched[-1][-2:], list(WORKSPACES))

    def test_which_key_closed_without_a_chord_leaves_no_mark(self) -> None:
        self.kitty.close(self.boss.window_id_map[OVERLAY_ID])
        self.kitty.tick()
        self.open_workspaces(self.kitty.pane)
        self.assertEqual(self.kitty.launched[-1][-2:], list(WORKSPACES))

    def test_the_mark_comes_off_when_the_action_raises(self) -> None:
        self.boss.failure = RuntimeError("broken on purpose")
        self.kitty.pick(GO_TO_WORKSPACE)
        self.assertNotIn(GAVE_WAY_MARK, vars(self.kitty.pane))
        ((title, report),) = self.boss.errors
        self.assertEqual(title, TITLE)
        self.assertIn("broken on purpose", report)


if __name__ == "__main__":
    unittest.main()

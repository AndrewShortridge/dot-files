"""Live: `ctrl+space a` runs Next waiting agent in a private kitty with this repo's watcher, through this checkout's
launcher and Chord spec (which_key_live.checkout_leader_map), and goes to the Waiting agent after the Target window,
across Workspaces and OS windows; pressed again it moves on to the next, a `done` or `error` Agent it went to Seen; with none
other than the Target window it opens the Agent picker over the Target window, and nothing else: no error window.

An Agent is made by printing an OSC 7501 report from a window's shell: the private kitty's `/bin/sh` marks no prompt,
so a `blocked` report stays until the test ends. kitty's waiting notifications are dropped (live_support). The Agent
picker is the installed kitty-picker; a test that opens it is skipped without it. ctrl+space and `a` are handed to
kitty's key dispatch on the active window, the Target window, in one turn of kitty's main loop, as typed at once.
"""

from __future__ import annotations

import os
from typing import Final

from kitty_remote.live_testing import QUIET_S, KeyPress, settled, wait_until
from live_support import (
    ALPHA,
    BETA,
    GAMMA,
    LiveWorkspaceTestCase,
    active_tab,
    focus_another_os_window,
    print_report,
    tab_sessions,
)
from pickers.agents import TITLE as AGENT_PICKER
from pickers.launcher import BINARY
from which_key_live import LEADER, checkout_leader_map

ARRIVAL_S: Final = 5.0
"""How long going to an Agent in another OS window may take: the compositor grants the raise."""
EMPTY: Final = "No matches"
"""What a Picker with no rows shows."""


class LiveNextWaitingAgentTest(LiveWorkspaceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(self.assertLogClean, self.kitty)

    def more_conf(self) -> tuple[str, ...]:
        return (checkout_leader_map(self),)

    def press_next_waiting_agent(self) -> None:
        """`ctrl+space a` over the active window, the Target window."""
        self.kitty.dispatch_keys([LEADER, KeyPress.typing("a")])

    def press_into_agent_picker(self, target: int) -> int:
        """`ctrl+space a` in window `target`, which opens the Agent picker over it in its tab, taking the focus, and no
        other window (kitty's error window); the Picker's window, once it draws."""
        if not os.access(BINARY, os.X_OK):
            self.skipTest(f"{BINARY} is not installed")
        before = self.kitty.window_ids()
        self.press_next_waiting_agent()
        picker = self.kitty.opened_since(before)
        if picker is None:
            self.fail(f"`ctrl+space a` opened no Picker: {self.kitty.ls()}")
        drawn = wait_until(lambda: AGENT_PICKER in self.kitty.screen_text(picker))
        self.assertTrue(drawn, f"the {AGENT_PICKER} never drew: {self.kitty.screen_text(picker)}")
        opened = settled(self.kitty.window_ids, QUIET_S) - before
        self.assertEqual(opened, {picker}, "another window opened: kitty's error window?")
        self.assertEqual(self.kitty.active_window(), picker, "the Picker did not take the focus")
        in_tab = {window["id"] for window in self.active_tab()["windows"]}
        self.assertLessEqual({target, picker}, in_tab, "the Picker is not in the Target window's tab")
        return picker

    def close_agent_picker(self, picker: int, target: int) -> None:
        """Escape in the Agent picker closes it, giving the focus back to window `target`."""
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the Agent picker stayed open")
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == target), "focus did not return to the target")

    def window_of(self, session: str, tab: int = 0) -> int:
        """The first window of `session`'s tab `tab`, its first tab 0."""
        tabs = [found for found in self.os_window()["tabs"] if tab_sessions(found) == {session}]
        return next(window["id"] for window in tabs[tab]["windows"] if window["session_name"] == session)

    def test_a_blocked_agent_in_another_workspace_is_gone_to_its_workspace_switched_to_and_it_stays_blocked(
        self,
    ) -> None:
        self.open(BETA, ALPHA)
        agent = self.window_of(BETA)
        print_report(self.kitty, agent, "blocked", kind="permission")

        self.press_next_waiting_agent()

        arrived = wait_until(lambda: self.active_sessions() == {BETA} and self.kitty.active_window() == agent)
        self.assertTrue(arrived, f"`ctrl+space a` did not go to the blocked Agent {agent}: {self.kitty.ls()}")
        self.assertEqual(self.record_states(agent), ["blocked"], "a `blocked` record went with the focus")

    def test_a_done_agent_in_another_os_window_is_gone_to_raising_its_os_window_and_seen(self) -> None:
        self.open(ALPHA)
        first = self.os_window()["id"]
        agent = self.window_of(ALPHA)
        second = focus_another_os_window(self.kitty)
        print_report(self.kitty, agent, "done")

        self.press_next_waiting_agent()

        def gone_to() -> bool:
            os_window = next(os_window for os_window in self.kitty.ls() if os_window["id"] == first)
            focused = any(window["id"] == agent and window["is_focused"] for window in active_tab(os_window)["windows"])
            return os_window["is_focused"] and focused

        arrived = wait_until(gone_to, ARRIVAL_S)
        self.assertTrue(arrived, f"`ctrl+space a` in OS window {second} did not raise {first}: {self.kitty.ls()}")
        self.assertTrue(self.seen(agent), "kitty did not count the Agent's `done` Seen once its window had focus")

    def test_with_the_target_window_the_only_waiting_agent_the_agent_picker_opens_over_it(self) -> None:
        self.open(BETA, ALPHA)
        target = self.kitty.active_window()
        if target is None:
            self.fail("kitty has no active window")
        print_report(self.kitty, target, "blocked", kind="permission")
        print_report(self.kitty, self.window_of(BETA), "working")

        picker = self.press_into_agent_picker(target)

        listed = wait_until(lambda: all(word in self.kitty.screen_text(picker) for word in ("blocked", "working")))
        self.assertTrue(listed, f"the Agent picker does not list both Agents: {self.kitty.screen_text(picker)}")
        self.assertEqual(self.active_workspace(), ALPHA, "the Workspace changed")
        self.assertEqual(self.record_states(target), ["blocked"])
        self.close_agent_picker(picker, target)

    def test_with_no_agent_the_agent_picker_opens_over_the_target_window_on_its_empty_state(self) -> None:
        self.open(ALPHA)
        target = self.kitty.active_window()
        if target is None:
            self.fail("kitty has no active window")

        picker = self.press_into_agent_picker(target)

        empty = wait_until(lambda: EMPTY in self.kitty.screen_text(picker))
        self.assertTrue(empty, f"the Agent picker is not on its empty state: {self.kitty.screen_text(picker)}")
        self.close_agent_picker(picker, target)

    def test_with_another_waiting_agent_no_picker_opens(self) -> None:
        self.open(ALPHA)
        target = self.kitty.active_window()
        agent = self.window_of(ALPHA, 1)
        print_report(self.kitty, agent, "blocked", kind="permission")
        before = self.kitty.window_ids()

        self.press_next_waiting_agent()

        self.assertTrue(self.arrives_at(agent), f"`ctrl+space a` from {target} did not go to {agent}")
        self.assertEqual(settled(self.kitty.window_ids, QUIET_S), before, "a window opened: a Picker or an error?")

    def test_successive_presses_visit_a_d_b_a_d_c(self) -> None:
        """A and D `blocked` and unanswered, B `done`, C `error`, reported in that order, so A has waited longest of the
        blocked and B of the others; the presses start from a window holding no record. Each Workspace switch lands on
        the Agent gone to, so no other `done` or `error` Agent is focused, and Seen, on the way."""
        self.open(BETA, GAMMA, ALPHA)
        a, d, b, c = self.window_of(BETA), self.window_of(GAMMA), self.window_of(ALPHA, 1), self.window_of(BETA, 1)
        print_report(self.kitty, a, "blocked", kind="permission")
        print_report(self.kitty, d, "blocked", kind="permission")
        print_report(self.kitty, b, "done")
        print_report(self.kitty, c, "error")
        names = {a: "A", d: "D", b: "B", c: "C"}

        visited: list[str] = []
        for expected in (a, d, b, a, d, c):
            self.press_next_waiting_agent()
            arrived = self.arrives_at(expected)
            self.assertTrue(
                arrived, f"after {visited}, `ctrl+space a` did not go to {names[expected]}: {self.kitty.ls()}"
            )
            visited.append(names[expected])
            if expected in {b, c}:
                self.assertTrue(self.seen(expected), f"kitty did not count {names[expected]} Seen once it had focus")

        self.assertEqual(self.record_states(a), ["blocked"], "a `blocked` record went with the focus")
        self.assertEqual(self.record_states(d), ["blocked"], "a `blocked` record went with the focus")

    def arrives_at(self, window_id: int) -> bool:
        """Whether window `window_id` becomes kitty's active window."""
        return wait_until(lambda: self.kitty.active_window() == window_id, ARRIVAL_S)

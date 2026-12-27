"""Live: the watcher raises a waiting notification through kitty's notification manager, for an unfocused OS window only,
a click on it goes to the Agent, and it is withdrawn when the Agent stops waiting or its window closes.

A private kitty with this repo's watcher and kitty.conf's `filter_notification` lines, so each notification shown is one
those rules let through: an Agent in OS window 1 starts waiting while OS window 2 has the compositor's
focus. Each test puts one real notification on the desktop, its message marked as a test, and withdraws it
(notification_probe), whatever happens. A notification counts as withdrawn once kitty no longer holds it in progress,
which is when the desktop says it closed it. A click is the call kitty's D-Bus handler makes for a click on the body
(notification_probe's `activate`), which carries no activation token: kitty raises OS window 1 with a token it asks
the compositor for itself, which the compositor grants because the private kitty has focus.
"""

from __future__ import annotations

from typing import Final

from kitty_remote.live_testing import QUIET_S, poll, settled, wait_until
from kitty_remote.tree import OSWindow
from kitty_workspaces.waiting_notification import APP_NAME
from live_support import (
    ALPHA,
    BETA,
    CONF_NOTIFICATION_FILTERS,
    DESKTOP_S,
    LiveWorkspaceTestCase,
    active_tab,
    focus_another_os_window,
    held_notifications_of,
    print_report,
    private_kitty,
    shown_notifications_of,
    tab_sessions,
)
from notification_probe import HeldNotification, ProbeMode

MESSAGE: Final = "TEST notification from a kitty-config live test (issues 20, 21, 22): ignore"
ACTIVATION_FAILED: Final = "on_activation handler failed"
"""What kitty logs when a notification's activation callback raises."""


class LiveWaitingNotificationTest(LiveWorkspaceTestCase):
    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(waiting_notifications=True, extra_conf=CONF_NOTIFICATION_FILTERS))
        self.kitty.add_recipe(ALPHA, 1)
        self.kitty.add_recipe(BETA, 1)
        self.addCleanup(self.assertLogClean, self.kitty)
        self.addCleanup(self.notifications, then="close")  # runs first: nothing of ours stays on the desktop

    def notifications(self, *, then: ProbeMode = "") -> list[HeldNotification]:
        """The notifications of ours kitty holds in progress; `then` withdraws them, or clicks and withdraws them."""
        return held_notifications_of(self.kitty, APP_NAME, then=then)

    def shown(self) -> list[HeldNotification]:
        """Our notifications, once the desktop says it shows one."""
        return shown_notifications_of(self.kitty, APP_NAME)

    def assert_shown_of(self, agent: int) -> None:
        """Assert the desktop shows one notification of ours, of the Agent `agent`."""
        self.assertEqual([held["channel_id"] for held in self.shown()], [agent])

    def withdrawn(self) -> bool:
        """Whether the desktop closed every notification of ours, within the time it may take."""
        return wait_until(lambda: not self.notifications(), DESKTOP_S)

    def second_os_window_focused(self) -> tuple[int, int]:
        """Open a second OS window and give it the compositor's focus alone; (the first OS window's id, the second's)."""
        first = self.os_window()["id"]
        return first, focus_another_os_window(self.kitty)

    def focus(self) -> dict[int, bool]:
        return {os_window["id"]: os_window["is_focused"] for os_window in self.kitty.ls()}

    def agent_of_alpha_behind(self) -> int:
        """Open alpha in OS window 1, then focus a second OS window; alpha's active window, the Agent."""
        self.open(ALPHA)
        agent = next(window["id"] for window in self.active_tab()["windows"] if window["is_active"])
        _ = self.second_os_window_focused()
        return agent

    def agent_of_beta_behind_alpha(self) -> tuple[int, int, int]:
        """Open beta, then alpha, in OS window 1, then focus a second OS window; (the first OS window's id, the
        second's, beta's window: the Agent)."""
        self.open(BETA, ALPHA)
        agent = next(
            window["id"]
            for tab in self.os_window()["tabs"]
            if tab_sessions(tab) == {BETA}
            for window in tab["windows"]
            if window["session_name"] == BETA
        )
        first, second = self.second_os_window_focused()
        return first, second, agent

    def os_window_of(self, os_window_id: int) -> OSWindow:
        return next(os_window for os_window in self.kitty.ls() if os_window["id"] == os_window_id)

    def gone_to(self, os_window_id: int, agent: int) -> bool:
        """Whether OS window `os_window_id` has the compositor's focus, shows beta and has the Agent's window focused."""
        os_window = self.os_window_of(os_window_id)
        tab = active_tab(os_window)
        focused = any(window["id"] == agent and window["is_focused"] for window in tab["windows"])
        return os_window["is_focused"] and tab_sessions(tab) == {BETA} and focused

    def test_an_agent_starting_to_wait_notifies_only_while_its_os_window_is_not_focused(self) -> None:
        agent = self.agent_of_alpha_behind()
        in_focused = self.kitty.active_window()
        if in_focused is None:
            self.fail("the focused OS window has no active window")

        print_report(self.kitty, in_focused, "blocked", kind="question", msg=MESSAGE)
        self.assertEqual(settled(self.notifications, QUIET_S), [], "an Agent in the focused OS window notified")

        print_report(self.kitty, agent, "blocked", kind="permission", msg=MESSAGE)
        expected: HeldNotification = {
            "desktop_id": 0,
            "created_by_desktop": True,
            "title": "Agent blocked: permission",
            "body": f"{MESSAGE}\n{ALPHA} › {ALPHA} 1",  # the recipe's first tab, named `alpha 1`
            "urgency": "Normal",
            "channel_id": agent,
        }
        self.assertEqual([{**held, "desktop_id": 0} for held in self.shown()], [expected])
        self.assertEqual(len(settled(self.notifications, QUIET_S)), 1, "the notification was raised more than once")

        self.notifications(then="close")
        self.assertTrue(self.withdrawn(), "the notification was not withdrawn")

    def test_a_blocked_agent_answered_has_its_notification_withdrawn(self) -> None:
        agent = self.agent_of_alpha_behind()
        print_report(self.kitty, agent, "blocked", kind="permission", msg=MESSAGE)
        self.assert_shown_of(agent)

        print_report(self.kitty, agent, "working", msg=MESSAGE)

        self.assertTrue(self.withdrawn(), f"answering the Agent left its notification: {self.notifications()}")

    def test_a_done_agent_seen_has_its_notification_withdrawn(self) -> None:
        agent = self.agent_of_alpha_behind()
        print_report(self.kitty, agent, "done", msg=MESSAGE)
        self.assert_shown_of(agent)

        self.kitty.focus_window(agent)

        self.assertTrue(self.seen(agent), "kitty did not count the Agent's `done` Seen once its window had focus")
        self.assertTrue(self.withdrawn(), f"the Agent Seen left its notification: {self.notifications()}")

    def test_done_then_blocked_while_unfocused_leaves_one_notification_the_new_one(self) -> None:
        agent = self.agent_of_alpha_behind()
        print_report(self.kitty, agent, "done", msg=MESSAGE)
        self.assertEqual([held["title"] for held in self.shown()], ["Agent done"])

        print_report(self.kitty, agent, "blocked", kind="permission", msg=MESSAGE)
        new = ("Agent blocked: permission", True)  # its title, shown by the desktop

        def only_the_new_one() -> list[HeldNotification] | None:
            found = self.notifications()
            return found if [(held["title"], held["created_by_desktop"]) for held in found] == [new] else None

        self.assertIsNotNone(poll(only_the_new_one, DESKTOP_S), f"not one notification: {self.notifications()}")
        self.assertEqual(len(settled(self.notifications, QUIET_S)), 1, "the old notification came back")

    def test_a_click_raises_the_agents_os_window_switches_to_its_workspace_and_focuses_it_seen(self) -> None:
        first, _, agent = self.agent_of_beta_behind_alpha()
        print_report(self.kitty, agent, "done", msg=MESSAGE)
        self.assert_shown_of(agent)

        self.notifications(then="activate")

        arrived = wait_until(lambda: self.gone_to(first, agent), DESKTOP_S)
        self.assertTrue(arrived, f"the click did not go to the Agent: {self.kitty.ls()}")
        self.assertTrue(self.seen(agent), "kitty did not count the Agent's `done` Seen once its window had focus")
        self.assertNotIn(ACTIVATION_FAILED, self.kitty.quiet_log())

    def test_a_click_on_a_blocked_agent_goes_there_and_its_record_stays(self) -> None:
        first, _, agent = self.agent_of_beta_behind_alpha()
        print_report(self.kitty, agent, "blocked", kind="permission", msg=MESSAGE)
        self.assert_shown_of(agent)

        self.notifications(then="activate")

        arrived = wait_until(lambda: self.gone_to(first, agent), DESKTOP_S)
        self.assertTrue(arrived, f"the click did not go to the Agent: {self.kitty.ls()}")
        self.assertEqual(self.record_states(agent), ["blocked"], "a `blocked` record went with the focus")

    def test_closing_the_agents_window_withdraws_its_notification(self) -> None:
        first, second, agent = self.agent_of_beta_behind_alpha()
        print_report(self.kitty, agent, "done", msg=MESSAGE)
        self.assert_shown_of(agent)

        self.kitty.close_window(agent)

        self.assertTrue(wait_until(lambda: self.kitty.window(agent) is None), f"window {agent} never closed")
        self.assertTrue(self.withdrawn(), f"closing the window left its notification: {self.notifications()}")
        self.assertEqual(settled(self.focus, QUIET_S), {first: False, second: True}, "closing the window moved focus")
